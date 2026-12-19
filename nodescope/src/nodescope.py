"""Local companion for v2rayN 7.25.6."""
import os
import sys
import ctypes
import json
import time
import traceback
from pathlib import Path

# Do not honour a browser or process-wide TLS debugging log path for website probes.
os.environ.pop("SSLKEYLOGFILE", None)
if __name__ == "__main__" and sys.platform in ("linux", "darwin") and sys.argv[1:2] == ["--nodescope-supervisor"]:
    from posixhost import supervise
    raise SystemExit(supervise(sys.argv[2:]))


def diagnostic(stage, error=None):
    # 不收集原始异常文本、命令行和绝对路径，防止带出节点或本机数据。
    report = dict(time=time.strftime("%Y-%m-%dT%H:%M:%S%z"), stage=stage,
                  platform=sys.platform, python=sys.version.split()[0])
    if error:
        report.update(error=type(error).__name__,
                      frames=[f"{Path(f.filename).name}:{f.lineno}:{f.name}"
                              for f in traceback.extract_tb(error.__traceback__)])
        for key in ("winerror", "errno", "verify_code"):
            value = getattr(error, key, None)
            if value is not None:
                report[key] = value
        if getattr(error, "library", None):
            report.update(library=error.library, reason=error.reason)
        if isinstance(error, ImportError):
            report["module"] = error.name
    return report


def write_report(report):
    if sys.platform == "win32":
        folder = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "NodeScope"
    else:
        folder = Path.home() / ".local/state/nodescope"
    try:
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        path = folder / "startup.json"
        path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        return path
    except OSError:
        return None


def dpi():
    try:
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except (OSError, AttributeError):
        ctypes.windll.user32.SetProcessDPIAware()


def set_icon(root, tk):
    source = Path(__file__).parent
    icon = source / "nodescope.ico"
    try:
        if sys.platform == "win32" and icon.is_file():
            # Tk 的 default 只设置窗口类图标，任务栏还可能向主窗口请求 WM_GETICON。
            root.iconbitmap(default=str(icon))
            root.iconbitmap(str(icon))
        else:
            root.iconphoto(True, tk.PhotoImage(master=root, file=source / "nodescope.png"))
    except tk.TclError:
        pass  # 资源解码失败不阻断主窗口。


def app_dirs():
    # 资源随程序，运行数据不能写进临时解包目录或 .app 内部。
    source = Path(__file__).resolve().parent
    if sys.platform == "darwin" and source.parent.name == "Contents":
        return Path.home() / "Library/Application Support/NodeScope/data", source / "native"
    base = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else source
    return base / "data", base / "native"


def main():
    check = "--startup-check" in sys.argv
    stage = "加载运行库"
    try:
        import tkinter as tk
        from tkinter import messagebox
        from control import Controller
        from desktop import Desktop

        stage = "创建窗口"
        if sys.platform == "win32":
            dpi()
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("reliable-ly0411.NodeScope")
        root = tk.Tk(className="NodeScope")
        root.withdraw()
        set_icon(root, tk)
        stage = "加载数据"
        data, native = app_dirs()
        store = Controller(data, native_dir=native, autoload=not check and "--self-test" in sys.argv)
        stage = "初始化界面"
        desktop = Desktop(root, store)
        if check:
            # 仅检查本机组件，使用空控制器，不枚举代理、读取节点或访问网络。
            root.update_idletasks()
            report = diagnostic("界面初始化成功")
            report["title"] = root.title()
            report["tk"] = root.tk.call("info", "patchlevel")
            root.destroy()
            stage = "本机 TLS 初始化"
            from probes import tls_context
            tls_context()
            return 0 if write_report(report) else 3
    except Exception as exc:
        error = exc.__cause__ or exc
        path = write_report(diagnostic(stage, error))
        text = f"{stage}失败（{type(error).__name__}）"
        text += f"\n诊断记录已保存到 {path}" if path else "\n无法写入本地诊断记录。"
        if sys.platform == "win32" and not check and "--self-test" not in sys.argv:
            ctypes.windll.user32.MessageBoxW(None, text, "NodeScope", 0x10)
        elif sys.stderr:
            print(text, file=sys.stderr)
        return 1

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
                from probes import probe, tls_context
                from isolation import listeners
                # 本机 TLS 初始化失败不能算作临时 blackhole 成功拦截。
                tls_context()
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

    def report(_, error, _traceback):
        write_report(diagnostic("界面回调", error))
        store.stop()
        if not closing:
            messagebox.showerror("节点连通性检测", "操作未能完成，已停止检测。请重新读取节点或重启工具。", parent=root)

    def load():
        store.load_initial()
        desktop.refresh()

    root.report_callback_exception = report
    root.protocol("WM_DELETE_WINDOW", close)
    # 先显示可用的空窗口，再定位客户端、只读加载节点。
    root.deiconify()
    root.after_idle(load)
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
