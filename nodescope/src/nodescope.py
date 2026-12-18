"""Local companion for v2rayN 7.25.6."""
import os
import sys
import ctypes
from pathlib import Path

# Do not honour a browser or process-wide TLS debugging log path for website probes.
os.environ.pop("SSLKEYLOGFILE", None)
if __name__ == "__main__" and sys.platform in ("linux", "darwin") and sys.argv[1:2] == ["--nodescope-supervisor"]:
    from posixhost import supervise
    raise SystemExit(supervise(sys.argv[2:]))
import tkinter as tk
from tkinter import messagebox
from control import Controller
from desktop import Desktop


def dpi():
    try:
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except (OSError, AttributeError):
        ctypes.windll.user32.SetProcessDPIAware()


def main():
    if sys.platform == "win32":
        dpi()
    root = tk.Tk()
    root.withdraw()
    icon = Path(__file__).with_name("nodescope.ico")
    if sys.platform == "win32" and icon.exists():
        root.iconbitmap(default=str(icon))
    base = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent
    store = Controller(base / "data")
    desktop = Desktop(root, store)
    if "--self-test" in sys.argv:
        # The optional local check uses only a temporary blackhole outbound.
        from isolation import Guard, Worker
        try:
            guard = Guard(store.path)
            root.update_idletasks()
            assert store.profiles and desktop.profile_map
            assert not store.busy and not store._cache_fail
            if "--local-check" in sys.argv:
                import threading
                from probes import probe
                from isolation import listeners
                flag = threading.Event()
                with Worker(guard, {"tag": "proxy", "protocol": "blackhole"}, flag) as worker:
                    assert worker.is_owner()
                    blocked = probe(worker.port, "GitHub", 1, flag)
                    assert blocked["code"] is None and blocked["state"] != "ok"
                    pid = worker.proc.pid
                assert not any(row[2] == pid for row in listeners())
            guard.verify()
            return 0
        except Exception:
            return 2
        finally:
            root.destroy()

    closing = False

    def finish():
        if store.busy:
            store.poll()
            root.after(60, finish)
        else:
            root.destroy()

    def close():
        nonlocal closing
        if closing:
            return
        closing = True
        if store.busy:
            store.stop()
        finish()

    def report(*_):
        store.stop()
        if not closing:
            messagebox.showerror("节点连通性检测", "操作未能完成，已停止检测。请重新读取节点或重启工具。", parent=root)

    root.report_callback_exception = report
    root.protocol("WM_DELETE_WINDOW", close)
    root.deiconify()
    try:
        root.mainloop()
    finally:
        if store.busy:
            store.stop()
            store._run.thread.join(5)
            store.poll()
    return 0


if __name__ == "__main__":
    sys.exit(main())
