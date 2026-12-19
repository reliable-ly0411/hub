"""Client for the local, opt-in v2rayN companion. No automatic launches."""
import ctypes as ct
import hashlib
import json
import mmap
import os
from pathlib import Path
import queue
import re
import secrets
import socket
import stat
import struct
import subprocess
import sys
import tempfile
import threading
import time

import isolation

_VERSION = "7.25.6"
_WINDOWS = sys.platform == "win32"
_EXE = "v2rayN.exe" if _WINDOWS else "v2rayN"
_LIMIT = 65536


class _Issue(Exception):
    """Only constant, displayable messages."""


def _win_version(path):
    from ctypes import wintypes as w
    lib = ct.WinDLL("version", use_last_error=True)
    size = lib.GetFileVersionInfoSizeW(str(path), None)
    if size <= 0 or size > 1024 * 1024:
        return ""
    buf = ct.create_string_buffer(size)
    if not lib.GetFileVersionInfoW(str(path), 0, size, buf):
        return ""
    ptr, length = ct.c_void_p(), w.UINT()

    def query(key):
        if lib.VerQueryValueW(buf, key, ct.byref(ptr), ct.byref(length)) and length.value:
            return ptr.value

    if query(r"\VarFileInfo\Translation"):
        lang, code = struct.unpack("<HH", ct.string_at(ptr, 4))
        prefix = f"\\StringFileInfo\\{lang:04x}{code:04x}\\"
        if query(prefix + "ProductVersion"):
            ver = ct.wstring_at(ptr).split("+")[0]
            if ver in (_VERSION, _VERSION + ".0"):
                return _VERSION
    if query("\\") and length.value >= 16:
        magic, _, ms, ls = struct.unpack("<4I", ct.string_at(ptr, 16))
        if magic == 0xFEEF04BD and not ls & 0xffff:
            return f"{ms >> 16}.{ms & 65535}.{ls >> 16}"
    return ""


def _version_ok(exe, native=False):
    if not exe.is_file() or exe.is_symlink() or not os.access(exe, os.X_OK):
        return False
    if native:
        marker = exe.with_name("NodeScope.version")
        if not marker.is_file() or marker.read_text(encoding="utf-8-sig").strip() != _VERSION:
            return False
    if _WINDOWS:
        return _win_version(exe) == _VERSION
    if native:
        return True
    if sys.platform == "darwin":
        info = exe.parent.parent / "Info.plist"
        if info.is_file():
            import plistlib
            with info.open("rb") as stream:
                version = plistlib.load(stream).get("CFBundleShortVersionString")
            if version:
                return version in (_VERSION, _VERSION + ".0")
    for name in ("v2rayN.version", "VERSION"):
        marker = exe.with_name(name)
        if marker.is_file():
            return marker.read_text(encoding="utf-8-sig").strip() == _VERSION
    deps = exe.with_name("v2rayN.deps.json")
    if deps.is_file():
        libs = json.loads(deps.read_text(encoding="utf-8-sig")).get("libraries", {})
        if "v2rayN/" + _VERSION in libs:
            return True
    with exe.open("rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as data:
        return re.search(rb"(?<![0-9.])7\.25\.6\+[0-9a-fA-F]{40}\b", data) is not None


def _check_install(root, native, bin_dir):
    if not all((root / "guiConfigs" / f).is_file() for f in ("guiNDB.db", "guiNConfig.json")):
        raise _Issue("请先选择已有的 v2rayN 7.25.6 数据目录。")
    if not isolation._core(root).is_file():
        raise _Issue("所选数据目录缺少 Xray 核心。")
    if bin_dir:
        candidates = [bin_dir]
    else:
        candidates = [root]
        if sys.platform == "darwin":
            candidates.extend([Path("/Applications/v2rayN.app/Contents/MacOS"),
                               Path.home() / "Applications/v2rayN.app/Contents/MacOS"])
        elif not _WINDOWS:
            candidates.extend([Path("/opt/v2rayN"), Path("/usr/local/share/v2rayN"),
                               Path("/usr/lib/v2rayN"), Path.home() / ".local/bin"])
    if not any(folder.resolve() != native.parent and _version_ok(folder / _EXE)
               for folder in candidates):
        raise _Issue("未核实原版 v2rayN 7.25.6，请检查程序目录或 V2RAYN_BIN。")
    if native.parent.is_symlink() or not _version_ok(native, native=True):
        raise _Issue("缺少匹配的 7.25.6 联动版，请核对 native 目录及版本标记。")


def tun_notice(root):
    """Stock v2rayN disables TUN if the host starts without its required privilege."""
    try:
        settings = json.loads((Path(root) / "guiConfigs/guiNConfig.json").read_text(encoding="utf-8-sig"))
        if (settings.get("TunModeItem") or {}).get("EnableTun"):
            if not _WINDOWS:
                return "当前平台启用了 TUN，无法保证联动启动时保留该状态，本次不启动。"
            if not ct.windll.shell32.IsUserAnAdmin():
                return "原版已开启 TUN。请先以管理员身份运行 NodeScope，避免联动版启动时关闭 TUN。"
    except (OSError, ValueError, AttributeError):
        return "无法核实原版 TUN 设置，请重新读取配置。"
    return ""


def _protect(data, decrypt=False):
    if not _WINDOWS:
        return data

    class Blob(ct.Structure):
        _fields_ = [("size", ct.c_uint32), ("ptr", ct.c_void_p)]

    buf = ct.create_string_buffer(data)
    source, target = Blob(len(data), ct.addressof(buf)), Blob()
    lib = ct.WinDLL("crypt32", use_last_error=True)
    func = lib.CryptUnprotectData if decrypt else lib.CryptProtectData
    if not func(ct.byref(source), None, None, None, None, 1, ct.byref(target)):
        raise OSError("DPAPI")
    try:
        return ct.string_at(target.ptr, target.size)
    finally:
        ct.windll.kernel32.LocalFree(ct.c_void_p(target.ptr))


def _save(path, sid, pid):
    payload = _protect(f"{sid}:{pid}".encode("ascii"))
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, temp = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(payload)
        os.replace(temp, path)
    finally:
        Path(temp).unlink(missing_ok=True)


def _load(path):
    if not path.is_file() or path.is_symlink():
        return None
    info = path.stat()
    if info.st_size > 4096 or (not _WINDOWS and (info.st_uid != os.geteuid() or info.st_mode & 0o077)):
        return None
    raw = _protect(path.read_bytes(), True)
    m = re.fullmatch(rb"([0-9a-f]{32}):([1-9][0-9]{0,9})", raw)
    return (m[1].decode(), int(m[2])) if m else None


def _windows_pipe(sid, pid, body, deadline):
    import msvcrt
    k = ct.WinDLL("kernel32", use_last_error=True)
    # Connect only locally. Validate the OS-reported owner before sending any IDs.
    with open(r"\\.\pipe\NodeScope-" + sid, "r+b", buffering=0) as stream:
        handle = ct.c_void_p(msvcrt.get_osfhandle(stream.fileno()))
        owner = ct.c_uint32()
        if not k.GetNamedPipeServerProcessId(handle, ct.byref(owner)) or owner.value != pid:
            raise OSError("pid")
        if stream.write(body) != len(body):
            raise OSError("write")
        available = ct.c_uint32()
        result = bytearray()
        while time.monotonic() < deadline and len(result) <= _LIMIT:
            if not k.PeekNamedPipe(handle, None, 0, None, ct.byref(available), None):
                raise OSError("pipe")
            if not available.value:
                time.sleep(.025)
                continue
            chunk = stream.read(min(4096, available.value))
            if not chunk:
                break
            result.extend(chunk)
            if b"\n" in result:
                return bytes(result)
    raise TimeoutError()


def _unix_pipe(sid, pid, body, deadline):
    path = "/tmp/ns-" + sid
    info = os.lstat(path)
    if not stat.S_ISSOCK(info.st_mode) or info.st_uid != os.geteuid():
        raise OSError("socket")
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        sock.settimeout(1)
        sock.connect(path)
        if sys.platform == "darwin":
            owner = sock.getsockopt(0, 2)  # SOL_LOCAL, LOCAL_PEERPID
        else:
            owner, uid, _ = struct.unpack("3i", sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
            if uid != os.geteuid():
                raise OSError("uid")
        if owner != pid:
            raise OSError("pid")
        sock.sendall(body)
        data = bytearray()
        while len(data) <= _LIMIT and time.monotonic() < deadline:
            sock.settimeout(max(.01, deadline - time.monotonic()))
            chunk = sock.recv(4096)
            if not chunk:
                break
            data.extend(chunk)
            if b"\n" in data:
                return bytes(data)
    raise TimeoutError()


def _request(sid, pid, op="ping", expected="", ids=(), mode=""):
    if not re.fullmatch("[a-f0-9]{32}", sid):
        raise ValueError("sid")
    data = json.dumps(dict(op=op, expected=expected, ids=ids, mode=mode),
                      separators=(",", ":")).encode("utf8") + b"\n"
    if len(data) > _LIMIT:
        raise _Issue("选择的节点过多。")
    deadline = time.monotonic() + (2 if op == "ping" else 30)
    raw = (_windows_pipe if _WINDOWS else _unix_pipe)(sid, pid, data, deadline)
    if len(raw) > _LIMIT or not raw.endswith(b"\n"):
        raise ValueError("size")
    reply = json.loads(raw.decode("utf-8-sig"))
    if (not isinstance(reply, dict) or reply.get("pid") != pid or type(reply.get("ok")) is not bool
            or not all(isinstance(reply.get(key), str) for key in ("message", "active", "previous"))):
        raise ValueError("reply")
    return reply


def _running(native):
    """No adoption of an unrelated stock process, even if its path is unavailable."""
    ours = set()
    for pid, _, name, path in isolation.host.processes():
        if name in {"v2rayn.exe", "v2rayn.nodescope.exe", "v2rayn", "v2rayn.nodescope"}:
            if not path or path != native:
                raise _Issue("原版或其他 v2rayN 正在运行。请自行退出后再启动联动版。")
            ours.add(pid)
    return ours


def _launch(root, native, sid):
    env = dict(os.environ, NODESCOPE_DATA=str(root), NODESCOPE_LINK=sid)
    # Do not pass a frozen Python application's private loader search path into .NET.
    if "LD_LIBRARY_PATH_ORIG" in env:
        env["LD_LIBRARY_PATH"] = env.pop("LD_LIBRARY_PATH_ORIG")
    elif getattr(sys, "frozen", False):
        env.pop("LD_LIBRARY_PATH", None)
    return subprocess.Popen([str(native)], cwd=str(native.parent), env=env,
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, start_new_session=not _WINDOWS)


def _fail(message):
    return {"ok": False, "active": "", "previous": "", "message": message, "pid": 0}


class Link:
    """UI-thread state. Filesystem, process inspection and IPC run off the UI thread."""
    def __init__(self, data_dir, native_dir=None):
        self.data = Path(data_dir).resolve()
        self.native = (native_dir or self.data.parent / "native") / _EXE
        self.companion = None
        if _WINDOWS and getattr(sys, "frozen", False):
            payload = Path(__file__).with_name("companion.zip")
            if payload.is_file():
                from portable import Companion
                self.companion = Companion(payload, self.data)
                self.native = self.companion.exe
        self.linked = self.switching = False
        self.status = "未连接联动版"
        self._root = self._session = self._saved_env = self._proc = None
        self._bin = isolation._program()
        self._queue = queue.SimpleQueue()
        self._lock = threading.Lock()
        self._next = 0
        self._generation = 0

    def _record(self, root):
        key = hashlib.sha256(os.path.normcase(str(root)).encode()).hexdigest()[:24]
        return self.data / ("link-" + key + ".bin")

    def _set_session(self, root, session):
        self.linked = bool(session)
        self._session = session
        if session and self._saved_env is None:
            self._saved_env = {k: os.getenv(k) for k in ("V2RAYN_BIN", "V2RAYN_HOME")}
            os.environ.update(V2RAYN_BIN=str(self.native.parent), V2RAYN_HOME=str(root))
        if not session and self._saved_env is not None:
            for key, value in self._saved_env.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value
            self._saved_env = None

    def _work(self, root, op, expected, ids, mode, session):
        record = self._record(root)
        if op == "ping" and not session and not record.is_file():
            return None, None
        if self._proc is not None and self._proc.poll() is not None:
            self._proc = None
        running = _running(self.native)
        if op in ("activate", "balance"):
            if not session or running != {session[1]}:
                raise _Issue("联动进程已变化，请重新连接。")
            return session, _request(*session, op, expected, ids, mode)
        if op == "connect" and not running:
            if self.companion:
                try:
                    self.companion.prepare()
                except (OSError, ValueError) as exc:
                    raise _Issue("无法展开或校验内置联动版，请检查写入权限与组件完整性。") from exc
            _check_install(root, self.native, self._bin)
            if (notice := tun_notice(root)):
                raise _Issue(notice)
            sid = secrets.token_hex(16)
            # Verify private storage is usable before launching a persistent application.
            _protect(b"test")
            if _running(self.native):
                raise _Issue("v2rayN 进程已变化，请重新连接。")
            self._proc = _launch(root, self.native, sid)
            session = sid, self._proc.pid
            _save(record, *session)
            deadline = time.monotonic() + 30
            while time.monotonic() < deadline:
                if self._proc.poll() is not None:
                    raise _Issue("联动版已退出，请检查版本及本机运行环境。")
                try:
                    if _running(self.native) == {session[1]}:
                        reply = _request(*session)
                        if reply["ok"]:
                            return session, reply
                except (OSError, ValueError):
                    pass
                time.sleep(.25)
            raise _Issue("联动版尚未就绪，将继续尝试连接。")
        if not running:
            return None, None
        if not session:
            session = _load(record)
            if not session or running != {session[1]}:
                raise _Issue("未识别当前联动进程，请核对数据目录。")
            _check_install(root, self.native, self._bin)
        if running != {session[1]}:
            raise _Issue("联动进程已变化。")
        reply = _request(*session)
        return (session if reply["ok"] else None), reply

    def _start(self, root, op, expected="", ids=(), mode=""):
        self._generation += 1
        generation = self._generation
        session = self._session
        self._next = float("inf")
        if op != "ping":
            self.switching = True
            self.status = "正在连接联动版…" if op == "connect" else "等待 v2rayN 确认…"

        def runner():
            with self._lock:
                try:
                    result = self._work(root, op, expected, ids, mode, session)
                except _Issue as exc:
                    result = None, _fail(str(exc))
                except Exception:
                    msg = ("未收到切换确认，请先核对 v2rayN 当前节点。" if op in ("activate", "balance")
                           else "无法确认本机联动连接，请检查目录、权限和进程。")
                    result = None, _fail(msg)
                self._queue.put((generation, root, op, *result))
        threading.Thread(target=runner, daemon=True, name="NodeScopeLink").start()

    def poll(self, root):
        root = Path(root)
        if self._root != root and not self.switching:
            self._set_session(root, None)
            self._root = root
            self._next = 0
            self.status = "未连接联动版"
        while not self._queue.empty():
            generation, target, op, session, reply = self._queue.get()
            if generation != self._generation:
                continue
            self._next = time.monotonic() + 3
            self.switching = False
            if target != root:
                self._set_session(root, None)
                self._next = 0
                continue
            self._set_session(root, session)
            self.status = ("联动版已连接" if session else
                           (reply or {}).get("message") or "未连接联动版")
            if op != "ping":
                return reply
        if not self.switching and time.monotonic() >= self._next:
            self._start(root, "ping")
        return None

    def connect(self, root):
        if self.switching:
            return "正在等待联动确认。"
        root = Path(root)
        if self.linked and self._root == root:
            return "联动版已连接。"
        self._set_session(root, None)
        self._root = root
        self._start(root, "connect")
        return ""

    def send(self, root, op, expected, ids, mode=""):
        if self.switching:
            return "正在等待联动确认。"
        if not self.linked or self._root != Path(root):
            return "请先连接对应目录的联动版。"
        if (op not in ("activate", "balance") or not isinstance(expected, str)
                or not isinstance(mode, str) or not isinstance(ids, list)
                or not all(isinstance(i, str) and i for i in ids)
                or (len(ids) != 1 if op == "activate" else len(ids) < 2)):
            return "联动操作或所选节点无效。"
        self._start(self._root, op, expected, list(ids), mode)
        return ""
