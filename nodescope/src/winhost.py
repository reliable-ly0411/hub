"""Small Win32 bindings used for read-only checks and child process ownership."""
import ctypes as c
from ctypes import wintypes as w
from pathlib import Path
import socket
import struct

k32 = c.WinDLL("kernel32", use_last_error=True)
iphlp = c.WinDLL("iphlpapi", use_last_error=True)
P = c.c_void_p
D = w.DWORD


def api(lib, name, out, *args):
    fn = getattr(lib, name)
    fn.restype = out
    fn.argtypes = list(args)
    return fn


class Entry(c.Structure):
    _fields_ = [
        ("size", D), ("usage", D), ("pid", D), ("heap", c.c_size_t),
        ("module", D), ("threads", D), ("parent", D), ("priority", w.LONG),
        ("flags", D), ("image", w.WCHAR * 260),
    ]


class Adapter(c.Structure):
    pass


Adapter._fields_ = [
    ("length", D), ("index", D), ("next", c.POINTER(Adapter)),
    ("id", c.c_char_p), ("unicast", P), ("anycast", P), ("multi", P),
    ("dns", P), ("suffix", c.c_wchar_p), ("description", c.c_wchar_p),
    ("name", c.c_wchar_p), ("mac", c.c_ubyte * 8), ("maclen", D),
    ("flags", D), ("mtu", D), ("kind", D), ("status", D),
]


class BasicLimits(c.Structure):
    _fields_ = [
        ("procTime", c.c_int64), ("jobTime", c.c_int64), ("flags", D),
        ("min", c.c_size_t), ("max", c.c_size_t), ("active", D),
        ("affinity", c.c_size_t), ("priority", D), ("schedule", D),
    ]


class Extended(c.Structure):
    _fields_ = [("basic", BasicLimits), ("io", c.c_uint64 * 6), ("memory", c.c_size_t * 4)]


close = api(k32, "CloseHandle", w.BOOL, P)
_snap = api(k32, "CreateToolhelp32Snapshot", P, D, D)
_first = api(k32, "Process32FirstW", w.BOOL, P, P)
_next = api(k32, "Process32NextW", w.BOOL, P, P)
_open = api(k32, "OpenProcess", P, D, w.BOOL, D)
_image = api(k32, "QueryFullProcessImageNameW", w.BOOL, P, D, P, P)
_create = api(k32, "CreateJobObjectW", P, P, P)
_set = api(k32, "SetInformationJobObject", w.BOOL, P, D, P, D)
_assign = api(k32, "AssignProcessToJobObject", w.BOOL, P, P)
_tcp = api(iphlp, "GetExtendedTcpTable", D, P, P, w.BOOL, D, D, D)
_adapters = api(iphlp, "GetAdaptersAddresses", D, D, D, P, P, P)


def child_job(process):
    """Attach only the subprocess created by us, BEFORE providing its stdin."""
    handle = _create(None, None)
    if not handle:
        raise c.WinError(c.get_last_error())
    info = Extended()
    info.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if not _set(handle, 9, c.byref(info), c.sizeof(info)) or not _assign(handle, int(process._handle)):
        err = c.get_last_error()
        close(handle)
        raise c.WinError(err)
    return handle


def image_path(pid):
    h = _open(0x1000, False, pid)
    if not h:
        return None
    try:
        size = D(32768)
        s = c.create_unicode_buffer(size.value)
        if _image(h, 0, s, c.byref(size)):
            return Path(s.value)
    finally:
        close(h)


def processes():
    h = _snap(2, 0)
    if h in (None, P(-1).value):
        raise c.WinError(c.get_last_error())
    try:
        e = Entry()
        e.size = c.sizeof(e)
        ok = _first(h, c.byref(e))
        while ok:
            if e.image.lower() in {"v2rayn.exe", "v2rayn.nodescope.exe", "xray.exe", "sing-box.exe"}:
                yield e.pid, e.parent, e.image.lower(), image_path(e.pid)
            ok = _next(h, c.byref(e))
    finally:
        close(h)


def _get_buffer(call):
    size = D(16384)
    for _ in range(4):
        b = c.create_string_buffer(size.value)
        ret = call(b, c.byref(size))
        if ret == 0:
            return b
        if ret not in (111, 122):
            raise c.WinError(ret)
    raise OSError("系统信息变化过快")


def adapters():
    buf = _get_buffer(lambda p, n: _adapters(0, 15, None, p, n))
    ptr = c.cast(buf, c.POINTER(Adapter))
    out = {}
    while ptr:
        item = ptr.contents
        if item.status == 1:
            out[item.name] = (item.index, item.id, item.description)
        ptr = item.next
    return out


def listeners(ipv6=True):
    rows = set()
    for family in ([socket.AF_INET, socket.AF_INET6] if ipv6 else [socket.AF_INET]):
        buf = _get_buffer(lambda p, n: _tcp(p, n, False, family, 3, 0))
        count = struct.unpack_from("<I", buf)[0]
        for i in range(count):
            if family == socket.AF_INET:
                addr, port, pid = struct.unpack_from("<4sH10xI", buf, 4 + i * 24 + 4)
            else:
                addr, port, pid = struct.unpack_from("<16s4xH30xI", buf, 4 + i * 56)
            rows.add((socket.inet_ntop(family, addr), socket.ntohs(port), pid))
    return rows
