"""Launch an isolated, disposable Xray worker. Never issue commands to other cores."""
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import threading
import time

import probes
WINDOWS = sys.platform == "win32"
if WINDOWS:
    import winhost as host
else:
    import posixhost as host
listeners = host.listeners
from diagnostics import Diagnostics


class ProtectionError(Exception):
    """Environment changed; stop the whole run."""


class NodeError(Exception):
    """A failure limited to one node."""


def field(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _app_dirs(table):
    names = {"v2rayn.exe", "v2rayn.nodescope.exe"} if WINDOWS else {"v2rayn", "v2rayn.nodescope"}
    return {pid: path.parent for pid, _, name, path in table
            if name in names and path and path.name.lower() in names}


def _program():
    override = os.getenv("V2RAYN_BIN")
    if override:
        path = Path(override).expanduser().resolve()
        return path / "Contents/MacOS" if path.suffix == ".app" else path


def _data_dirs():
    if WINDOWS:
        if os.getenv("LOCALAPPDATA"):
            yield Path(os.environ["LOCALAPPDATA"]) / "v2rayN"
        yield Path.home() / "v2rayN"
    else:
        if sys.platform == "darwin":
            yield Path.home() / "Library/Application Support/v2rayN"
        yield Path(os.getenv("XDG_DATA_HOME") or Path.home() / ".local/share") / "v2rayN"
        yield Path(os.getenv("XDG_CONFIG_HOME") or Path.home() / ".config") / "v2rayN"


def find_install():
    if os.getenv("V2RAYN_HOME"):
        return Path(os.environ["V2RAYN_HOME"]).expanduser().resolve()
    program = _program()
    try:
        running = list(_app_dirs(host.processes()).values())
    except OSError:
        running = []
    candidates = ([program] if program else running) + list(_data_dirs())
    for path in candidates:
        if (path / "guiConfigs/guiNDB.db").is_file():
            return path
    return candidates[0] if candidates else Path.home() / "v2rayN"


def _core(root):
    return root / ("bin/xray/xray.exe" if WINDOWS else "bin/xray/xray")


def _listeners(pids, ipv6=True):
    return host.listeners(ipv6) if WINDOWS else host.listeners(ipv6, pids=pids)


def direct_rule(pre, core):
    """Only accept a positively identified, unconditional process-path direct rule."""
    direct = {o["tag"] for o in pre.get("outbounds", []) if o.get("type") == "direct"
              and "tag" in o and not o.get("detour")}
    for rule in pre.get("route", {}).get("rules", []):
        action = rule.get("action", "route")
        paths = rule.get("process_path", [])
        if isinstance(paths, str):
            paths = [paths]
        if (action == "route" and rule.get("outbound") in direct
                and set(rule) <= {"process_path", "action", "outbound"}
                and any(Path(p) == core for p in paths)):
            return True
        if action == "reject":
            continue
        if action == "hijack-dns" and rule.get("port") in (53, [53]):
            continue
        # A fallback above the path rule could silently send traffic to the selected node.
        return False
    return False


def _read_state(root):
    exe = _core(root)
    gui = field(root / "guiConfigs/guiNConfig.json")
    main_file = root / "binConfigs/config.json"
    main = field(main_file)
    ports = {i["port"] for i in main["inbounds"] if isinstance(i.get("port"), int)}
    if not ports:
        raise ProtectionError("没有识别出当前代理监听端口，已停止检测。")
    table = list(host.processes())
    dirs = _app_dirs(table)
    program = _program()
    split = (not WINDOWS and root in _data_dirs()) or (
        WINDOWS and os.getenv("LOCALAPPDATA") and root == Path(os.environ["LOCALAPPDATA"]) / "v2rayN")
    explicit_home = os.getenv("V2RAYN_HOME")
    split = split or (explicit_home and Path(explicit_home).expanduser().resolve() == root)
    app = {pid for pid, path in dirs.items()
           if (path == program if program else path == root or split)}
    cores = {pid for pid, parent, _, filename in table if parent in app and filename == exe}
    bindings = frozenset((addr, p, pid) for addr, p, pid in _listeners(cores)
                         if p in ports and pid in cores)
    if not app or not cores or {p for _, p, _ in bindings} != ports:
        raise ProtectionError("无法确认正在运行的 v2rayN 与主 Xray 端口，请检查安装目录和当前连接。\n如果已开启 TUN，请关闭 TUN 后再进行测试。")
    pre_file = root / "binConfigs/configPre.json"
    adapters = host.adapters()
    active_tuns = {n: a for n, a in adapters.items()
                   if "sing-tun" in (a[2] or "").lower() or "singbox_tun" in n.lower()}
    active_config = bool(gui.get("TunModeItem", {}).get("EnableTun"))
    if not WINDOWS and (active_config or active_tuns):
        raise ProtectionError("无法确认 Linux/macOS 活动隧道的独立路由，已停止检测。\n请关闭 TUN 后再进行测试。")
    tun = None
    if active_config:
        pre = field(pre_file)
        names = {i.get("interface_name") for i in pre.get("inbounds", []) if i.get("type") == "tun"}
        tuns = {n: a for n, a in adapters.items() if n in names}
        procs = frozenset(pid for pid, parent, _, filename in table
                          if parent in app and filename == root / "bin/sing_box/sing-box.exe")
        if not procs or len(tuns) != 1 or set(active_tuns) - names:
            raise ProtectionError("TUN 状态不一致，出于保护已暂停。请等现有连接稳定后再试。")
        if not direct_rule(pre, exe):
            raise ProtectionError("无法确认 TUN 对当前 Xray 路径的独立路由，未进行检测。\n请关闭 TUN 后再进行测试。")
        tun = (procs, tuple(tuns.items()), hashlib.sha256(pre_file.read_bytes()).digest())
    elif active_tuns:
        raise ProtectionError("发现其他活动的 sing-box TUN，无法确认流量路径。")
    return (frozenset(app), bindings, gui.get("IndexId"), gui.get("SystemProxyItem"),
            hashlib.sha256(main_file.read_bytes()).digest(), tun, exe.stat().st_mtime_ns)


class Guard:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.core = _core(self.root)
        if self.core.drive.startswith("\\") or not self.core.is_file() or self.core.resolve() != self.core:
            raise ProtectionError("请选择本机 v2rayN 目录，程序只使用其原路径下的 Xray。")
        self._state = self.state()
        self.ports = {p for _, p, _ in self._state[1]}

    def state(self):
        try:
            return _read_state(self.root)
        except (ValueError, KeyError, TypeError, OSError, AttributeError, subprocess.SubprocessError) as exc:
            if isinstance(exc, OSError) and "psutil" in str(exc):
                raise ProtectionError("Linux/macOS 需要安装 psutil 6.0 或更高版本。") from exc
            raise ProtectionError("无法核实原代理与 TUN 配置，检测已停止。") from exc

    def verify(self):
        if self._state != self.state():
            raise ProtectionError("发现当前节点、主代理或 TUN 已变化，已停止本次检测。")


def safe_server(server, port):
    if not isinstance(port, int) or not 1 <= port <= 65535 or port == 53 or not server:
        return False
    try:
        addr = ipaddress.ip_address(server.strip("[]"))
        return addr.is_global and not addr.is_multicast
    except ValueError:
        host = server.lower().rstrip(".")
        return ("." in host and not host.endswith((".localhost", ".local", ".internal"))
                and all(c.isalnum() or c in ".-_" for c in host)
                and any(c.isalpha() for c in host))


_BROWSER_HOSTS = ("gemini.google.com", "www.gstatic.com", "ssl.gstatic.com",
                  "fonts.gstatic.com", "fonts.googleapis.com", "lh3.googleusercontent.com")


def core_config(outbound, port, *, browser=False):
    # No API, inbound sharing, transparent interception, system proxy or direct fallback.
    if (not outbound or outbound.get("protocol") not in
            {"vmess", "shadowsocks", "vless", "trojan", "hysteria", "hysteria2", "blackhole"}
            or outbound.get("tag") != "proxy" or outbound.get("proxySettings")):
        raise NodeError("不支持的节点配置")
    return {
        "log": {"loglevel": "info"},
        "inbounds": [{"tag": "probe", "listen": "127.0.0.1", "port": port,
                      "protocol": "socks", "settings": {"auth": "noauth", "udp": False}}],
        "outbounds": [{"protocol": "blackhole", "tag": "deny"}, outbound],
        "routing": {"domainStrategy": "AsIs", "rules": [
            {"type": "field", "inboundTag": ["probe"], "network": "tcp", "port": "443",
             "domain": ["full:" + h for h in (_BROWSER_HOSTS if browser else probes.PROBE_HOSTS)],
             "outboundTag": "proxy"}]},
    }


def clean_env():
    return {key: val for key, val in os.environ.items()
            if not key.lower().startswith(("xray", "v2ray", "sslkeylogfile"))
            and key.lower() not in ("http_proxy", "https_proxy", "all_proxy", "no_proxy")}


class Worker:
    _lock = threading.Lock()

    def __init__(self, guard, outbound, cancel, *, browser=False):
        self.browser = browser
        self.guard, self.outbound, self.cancel = guard, outbound, cancel
        self.proc = self.job = self.port = None
        self.diagnostic = Diagnostics()

    def __enter__(self):
        try:
            with self._lock:
                if self.cancel.is_set():
                    raise NodeError("已停止")
                self.guard.verify()
                with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                    if WINDOWS:
                        s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
                    s.bind(("127.0.0.1", 0))
                    self.port = s.getsockname()[1]
                    if self.port in self.guard.ports:
                        raise ProtectionError("临时端口与主代理冲突，已停止。")
                    data = json.dumps(core_config(self.outbound, self.port, browser=self.browser),
                                      ensure_ascii=False).encode()
                    if WINDOWS:
                        self.proc = subprocess.Popen(
                            [str(self.guard.core), "run", "-format", "json", "-config", "stdin:"],
                            cwd=str(self.guard.core.parent), stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=clean_env(),
                            creationflags=subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS)
                        self.job = host.child_job(self.proc)
                    else:
                        self.proc = host.Supervised(self.guard.core, clean_env())
                    self.diagnostic.start(self.proc.stdout)
                with self.proc.stdin as pipe:
                    pipe.write(data)
                until = time.monotonic() + 4
                while time.monotonic() < until and not self.cancel.is_set():
                    if self.proc.poll() is not None:
                        raise NodeError("Xray 未能加载该配置，或临时端口不可用")
                    if self.is_owner():
                        return self
                    self.cancel.wait(0.025)
                raise NodeError("临时核心未就绪")
        except BaseException as exc:
            self.close()
            if isinstance(exc, OSError):
                raise ProtectionError("临时核心无法安全启动或加入进程保护，已停止。") from exc
            raise

    def is_owner(self):
        return (self.proc.poll() is None and
                ("127.0.0.1", self.port, self.proc.pid) in _listeners({self.proc.pid}, False))

    def close(self):
        if self.job is not None:
            host.close(self.job)
            self.job = None
        if self.proc is not None:
            if not WINDOWS:
                self.proc.kill()
            if self.proc.stdin and not self.proc.stdin.closed:
                self.proc.stdin.close()
            try:
                self.proc.wait(timeout=0.45)
            except subprocess.TimeoutExpired:
                # Handle-specific. Never search for or terminate by executable name or PID.
                self.proc.kill()
                self.proc.wait(timeout=2)
            self.diagnostic.finish()
            if self.proc.stdout and not self.proc.stdout.closed:
                self.proc.stdout.close()
            self.proc = None

    def __exit__(self, *_):
        self.close()
