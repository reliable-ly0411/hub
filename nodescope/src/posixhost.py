"""POSIX inspection and one-child supervisor. No system-wide process mutation."""
import os
from pathlib import Path
import select
import socket
import stat
import subprocess
import sys


def _ps():
    try:
        import psutil
    except ImportError as exc:
        raise OSError("Linux/macOS 需要 psutil>=6.0") from exc
    if not hasattr(psutil.Process, "net_connections"):
        raise OSError("需要 psutil>=6.0")
    return psutil


def processes():
    ps = _ps()
    for proc in ps.process_iter():
        try:
            if proc.uids().effective != os.geteuid():
                continue
            path = Path(proc.exe())
            name = path.name.lower()
            if name in {"v2rayn", "v2rayn.nodescope", "xray", "sing-box"}:
                yield proc.pid, proc.ppid(), name, path
        except (ps.NoSuchProcess, ps.AccessDenied):
            continue


def listeners(ipv6=True, *, pids=None):
    # macOS does not allow system-wide socket enumeration without root.
    ps = _ps()
    out = set()
    if pids is None:
        pids = {pid for pid, _, name, _ in processes() if name == "xray"}
    for pid in pids:
        try:
            proc = ps.Process(pid)
            if proc.uids().effective != os.geteuid() or Path(proc.exe()).name.lower() != "xray":
                continue
            for c in proc.net_connections(kind="tcp" if ipv6 else "tcp4"):
                if c.status == ps.CONN_LISTEN and c.laddr:
                    out.add((c.laddr.ip, c.laddr.port, pid))
        except ps.NoSuchProcess:
            continue
        except ps.AccessDenied as exc:
            raise OSError("无法检查当前用户的 Xray 监听端口") from exc
    return out


def _mac_routes():
    # Idle macOS utun devices normally carry link-local IPv6 routes.
    result = set()
    for family in ("inet", "inet6"):
        data = subprocess.check_output(["/usr/sbin/netstat", "-rn", "-f", family],
                                       env={"LC_ALL": "C"}, text=True, timeout=3)
        header = None
        for line in data.splitlines():
            fields = line.split()
            if "Netif" in fields and "Destination" in fields:
                header = fields.index("Netif")
            elif header is not None and fields:
                if len(fields) <= header:
                    raise OSError("路由表格式未知")
                if not fields[0].lower().startswith(("fe80:", "ff01:", "ff02:")):
                    result.add(fields[header])
        if header is None:
            raise OSError("无法核实路由表")
    return result


def _linux_tunnel(name):
    base = Path("/sys/class/net") / name
    kind = int((base / "type").read_text())
    flags = base / "tun_flags"
    if not flags.exists():
        return name.lower().startswith("tap") or kind in {512, 768, 769, 776, 778, 823, 65534}

    # Linux 的 TUN 和 TAP 都有 tun_flags。按 if_tun.h 取低四位，例如 0x5002 是 IFF_TAP。
    try:
        device = int(flags.read_text(), 0) & 0x000F
    except (OSError, ValueError):
        return True
    # 只有以太网 TAP 且确实从属于 Linux 网桥，才按普通二层端口处理。
    return not (kind == 1 and device == 0x0002 and (base / "master/bridge").is_dir())


def adapters():
    """Refuse active tunnels even when their interface name was customized."""
    mac = sys.platform == "darwin"
    if not mac and sys.platform != "linux":
        raise OSError("平台不支持")
    routed = _mac_routes() if mac else set()
    out = {}
    stats = _ps().net_if_stats()
    if not stats:
        raise OSError("无法核实网络接口")
    for name, item in stats.items():
        if not item.isup:
            continue
        flags = set(item.flags.split(","))
        tunnel = ("pointopoint" in flags or "point-to-point" in flags
                  or name.lower().startswith(("tun", "utun", "wg", "ppp", "vpn", "ipsec", "singbox")))
        if mac:
            if name.startswith("utun") and name not in routed:
                continue
            tunnel |= name.lower().startswith("tap")
        else:
            tunnel |= _linux_tunnel(name)
        if tunnel:
            out[name] = (socket.if_nametoindex(name), None, "sing-tun/unknown")
    return out


def supervise(args):
    """Wait for either the private parent pipe to close or this one child to exit."""
    if len(args) != 3:
        return 2
    rx, tx = map(int, args[:2])
    core = Path(args[2])
    if (rx == tx or min(rx, tx) < 3 or not core.is_absolute() or core.name != "xray"
            or not all(stat.S_ISFIFO(os.fstat(fd).st_mode) for fd in (rx, tx))):
        return 2
    import signal
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))
    child = None
    try:
        child = subprocess.Popen([str(core), "run", "-format", "json", "-config", "stdin:"],
                                 close_fds=True)
        os.write(tx, str(child.pid).encode("ascii"))
        os.close(tx)
        while child.poll() is None:
            if select.select([rx], [], [], 0.1)[0]:
                break
    finally:
        if child is not None:
            if child.poll() is None:
                child.kill()
            child.wait()
    return child.returncode


class Supervised:
    """Popen-like facade. Only the supervisor holds the Xray process handle."""
    def __init__(self, core, env):
        rx, self._stop = os.pipe()
        info, tx = os.pipe()
        self._parent = None
        try:
            if getattr(sys, "frozen", False):
                cmd = [sys.executable, "--nodescope-supervisor"]
            else:
                cmd = [sys.executable, "-I", "-S", str(Path(__file__).resolve())]
            self._parent = subprocess.Popen(
                cmd + [str(rx), str(tx), str(core)], cwd=str(core.parent), env=env,
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                pass_fds=(rx, tx), start_new_session=True)
            self.stdin, self.stdout = self._parent.stdin, self._parent.stdout
            os.close(tx)
            tx = None
            if not select.select([info], [], [], 5)[0]:
                raise OSError("监护进程启动超时")
            value = os.read(info, 32)
            if not value.isdigit():
                raise OSError("无法创建受保护的临时进程")
            self.pid = int(value)
        except BaseException:
            self.kill()
            if self._parent is not None:
                self.stdin.close()
                self._parent.wait(timeout=3)
                self.stdout.close()
            raise
        finally:
            os.close(rx)
            os.close(info)
            if tx is not None:
                os.close(tx)

    def poll(self):
        return self._parent.poll()

    def wait(self, timeout):
        return self._parent.wait(timeout=timeout)

    def kill(self):
        # The same EOF is generated on crash or hard termination of the UI.
        if self._stop is not None:
            os.close(self._stop)
            self._stop = None


if __name__ == "__main__":
    raise SystemExit(supervise(sys.argv[1:]))
