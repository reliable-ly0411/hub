"""Optional anonymous Gemini rendering in a fresh, short-lived Chromium profile."""
from html.parser import HTMLParser
import math
from contextlib import contextmanager
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time

from probes import classify_rendered_gemini

_MAX_DOM = 8 * 1024 * 1024
_WINDOWS = sys.platform == "win32"


def _browser():
    candidates = []
    if _WINDOWS:
        for var in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
            root = os.environ.get(var)
            if root and os.path.isabs(root):
                candidates.extend(Path(root) / rel for rel in ("Google/Chrome/Application/chrome.exe",
                    "Microsoft/Edge/Application/msedge.exe", "Chromium/Application/chrome.exe"))
    else:
        if sys.platform == "darwin":
            for root in (Path("/Applications"), Path.home() / "Applications"):
                for name in ("Google Chrome", "Microsoft Edge", "Chromium"):
                    candidates.append(root / f"{name}.app/Contents/MacOS/{name}")
        for name in ("google-chrome-stable", "google-chrome", "chromium", "chromium-browser",
                     "microsoft-edge-stable", "microsoft-edge"):
            path = shutil.which(name)
            if path and os.path.isabs(path):
                candidates.append(Path(path))
    return next((str(p) for p in candidates if p.is_file() and os.access(p, os.X_OK)), None)


def _args(exe, profile, port, seconds):
    return [exe, "--headless=new", "--dump-dom", "--incognito", "--no-first-run",
            "--no-default-browser-check", "--disable-background-networking", "--disable-sync",
            "--disable-extensions", "--disable-component-update", "--disable-default-apps",
            "--disable-domain-reliability", "--disable-breakpad", "--disable-crash-reporter",
            "--disable-quic", "--disable-notifications", "--virtual-time-budget=5000",
            "--disable-features=MediaRouter,OptimizationHints,AutofillServerCommunication,Translate,DnsOverHttps",
            "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
            "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1",
            "--proxy-bypass-list=<-loopback>", f"--proxy-server=socks5://127.0.0.1:{port}",
            f"--user-data-dir={profile}", f"--timeout={max(1, int((seconds - 1) * 1000))}",
            "https://gemini.google.com/app"]


class _Visible(HTMLParser):
    # dump-dom cannot supply computed CSS or the browser's final navigation URL.
    _VOID = frozenset("area base br col embed hr img input link meta param source track wbr".split())
    _SKIP = frozenset("script style template noscript iframe svg canvas object title".split())

    def __init__(self):
        super().__init__()
        self.stack = []
        self.in_body = False
        self.hidden = 0
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag == "body":
            self.in_body = True
        if not self.in_body or tag in self._VOID:
            return
        if len(self.stack) >= 512:
            raise ValueError("DOM nesting limit")
        attrs = dict(attrs)
        style = re.sub(r"\s+", "", (attrs.get("style") or "").lower())
        hidden = (tag in self._SKIP or "hidden" in attrs
                  or (attrs.get("aria-hidden") or "").lower() == "true"
                  or "hidden" in (attrs.get("class") or "").split()
                  or re.search(r"(?:^|;)(?:display:none|visibility:(?:hidden|collapse)|opacity:0)(?:!important)?(?:;|$)", style) is not None)
        self.stack.append((tag, hidden))
        self.hidden += hidden

    def handle_endtag(self, tag):
        if not self.in_body or tag in self._VOID:
            return
        if tag == "body":
            self.in_body = False
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                self.hidden -= sum(h for _, h in self.stack[i:])
                del self.stack[i:]
                return

    def handle_data(self, data):
        if self.in_body and not self.hidden:
            self.parts.append(data)


def _interpret(dom):
    page = _Visible()
    page.feed(dom.decode("utf-8", "replace"))
    page.close()
    text = " ".join(" ".join(page.parts).split())
    if not text or re.search(r"\b(?:ERR_|DNS_PROBE_)[A-Z_]+\b", text):
        return "unknown", "浏览器未返回可识别的站点正文"
    detected = classify_rendered_gemini(text)
    if detected[0] == "unknown" and len(text) < 70 and "gemini" not in text.casefold() and ("登录" in text or "sign in" in text.casefold()):
        return "unknown", "匿名页面仅显示登录或导航入口，无法确认对话权限"
    return detected


def _attach_windows(proc):
    # Popen closes the primary thread handle. Find the still-suspended thread
    # by the PID of this child, then resume only after the kill-on-close job is set.
    import ctypes as c
    import winhost as win
    job = win.child_job(proc)
    try:
        first = win.api(win.k32, "Thread32First", win.w.BOOL, win.P, win.P)
        nxt = win.api(win.k32, "Thread32Next", win.w.BOOL, win.P, win.P)
        openthread = win.api(win.k32, "OpenThread", win.P, win.D, win.w.BOOL, win.D)
        resume = win.api(win.k32, "ResumeThread", win.D, win.P)
        snap = win._snap(4, 0)
        if snap in (None, win.P(-1).value):
            raise OSError("Thread snapshot unavailable")
        try:
            entry = (win.D * 7)()
            entry[0] = c.sizeof(entry)
            ok = first(snap, c.byref(entry))
            while ok:
                if entry[3] == proc.pid:
                    thread = openthread(2, False, entry[2])
                    if not thread:
                        break
                    try:
                        if resume(thread) == 1:
                            return lambda: win.close(job)
                    finally:
                        win.close(thread)
                    break
                ok = nxt(snap, c.byref(entry))
            raise OSError("Child did not start")
        finally:
            win.close(snap)
    except BaseException:
        win.close(job)
        raise


def _capture(args, deadline, cancel):
    env = {k: v for k, v in os.environ.items()
           if not k.lower().endswith("_proxy") and k.upper() not in (
               "CHROME_USER_DATA_DIR", "CHROME_CONFIG_HOME", "CHROME_LOG_FILE", "SSLKEYLOGFILE",
               "CHROME_FLAGS", "CHROMIUM_FLAGS", "CHROME_EXTRA_ARGS")}
    options = ({"creationflags": subprocess.CREATE_NO_WINDOW | 0x04} if _WINDOWS
               else {"start_new_session": True})
    proc = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, env=env, **options)
    close_job = None
    data = bytearray()
    done = threading.Event()

    def receive():
        try:
            with proc.stdout as stream:
                while len(data) <= _MAX_DOM:
                    chunk = stream.read1(65536)
                    if not chunk:
                        done.set()
                        return
                    data.extend(chunk)
        except (OSError, ValueError):
            pass

    worker = threading.Thread(target=receive, daemon=True)
    try:
        if _WINDOWS:
            close_job = _attach_windows(proc)
        worker.start()
        while True:
            if cancel.is_set():
                return None, "已取消匿名渲染"
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return None, "匿名渲染超时"
            if not worker.is_alive() and not done.is_set():
                return None, "渲染结果过大或读取失败"
            try:
                status = proc.wait(timeout=min(0.08, remaining))
            except subprocess.TimeoutExpired:
                continue
            if status:
                return None, "独立浏览器异常退出"
            if done.wait(min(0.08, remaining)):
                return bytes(data), ""
    finally:
        if close_job:
            close_job()
        elif not _WINDOWS:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        if proc.poll() is None:
            try:
                proc.kill()
            except (ProcessLookupError, PermissionError):
                # Job termination may already be in progress.
                pass
        proc.wait(timeout=1)
        if worker.ident is None:
            proc.stdout.close()
        else:
            worker.join(timeout=0.3)


@contextmanager
def _profile():
    temp = tempfile.TemporaryDirectory(prefix="gemini-check-")
    try:
        yield temp.name
    finally:
        # Windows may release profile locks shortly after closing the job.
        for attempt in range(6):
            try:
                temp.cleanup()
                break
            except OSError:
                if attempt == 5:
                    raise
                time.sleep(0.08)


def rendered_gemini(port: int, timeout: float, cancel: threading.Event) -> dict:
    """Render only the anonymous /app page. No user profile or HTTP status is read."""
    start = time.monotonic()

    def result(state, detail):
        return {"label": "Gemini 匿名渲染", "state": state, "detail": detail,
                "phase": "浏览器渲染", "code": None, "ms": round((time.monotonic() - start) * 1000)}

    if cancel.is_set():
        return result("unknown", "已取消匿名渲染")
    if type(port) is not int or not 1 <= port <= 65535 or not math.isfinite(timeout) or timeout <= 0:
        return result("unknown", "匿名渲染参数无效")
    deadline = start + timeout
    try:
        exe = _browser()
        if not exe:
            return result("unknown", "未找到可用的 Chrome、Edge 或 Chromium")
        with _profile() as profile:
            if cancel.is_set() or time.monotonic() >= deadline:
                return result("unknown", "渲染已取消或超时")
            dom, reason = _capture(_args(exe, profile, port, timeout), deadline, cancel)
        if dom is None:
            return result("unknown", reason)
        classification = _interpret(dom)
        if cancel.is_set() or time.monotonic() >= deadline:
            return result("unknown", "渲染已取消或超时")
        return result(*classification)
    except (OSError, ValueError, subprocess.SubprocessError, AssertionError, ImportError):
        return result("unknown", "独立浏览器启动、渲染或清理失败")
