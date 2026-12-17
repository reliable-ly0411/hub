"""Scheduling, cancellation, guard supervision and site-level results."""
from concurrent.futures import ThreadPoolExecutor
from queue import Queue, Empty
import threading
import time
from isolation import NodeError, ProtectionError, Worker, safe_server
from probes import SITES, joint_probe as probe
from rendercheck import rendered_gemini

_BROWSER_SLOT = threading.BoundedSemaphore(1)

RETRYABLE = frozenset(("timeout", "network", "reset", "eof", "unreachable", "dns", "refused", "transport"))
FAILED = RETRYABLE | {"error", "tls", "unknown", "limited", "blocked", "region", "challenge", "auth",
                      "certificate", "server", "socks", "proxy_auth", "partial", "risk"}


def _gemini_verdict(record):
    for item in record.get("checks", ()):
        if item["state"] == "region":
            record.update(state="region", detail=item["label"] + "明确提示地区受限",
                          phase=item["phase"], code=item["code"])
            return


def result(state, detail):
    return dict(state=state, ms=None, code=None, detail=detail)


def timestamp():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def plan(profiles, ids, sites, results, failed_only):
    selected = set(ids)
    output = []
    for p in profiles:
        if p.id not in selected:
            continue
        targets = tuple(s for s in SITES if s in sites and
                        (not failed_only or results.get(p.id, {}).get(s, {}).get("state") in FAILED))
        if targets:
            output.append((p, targets))
    return output


class Run:
    """One node per worker with independent anonymous endpoint checks."""
    def __init__(self, guard, jobs, concurrency, timeout, retry, render_gemini=False):
        self.guard, self.timeout, self.retry = guard, timeout, retry
        self.render_gemini = render_gemini
        self.concurrency = min(5, max(1, concurrency), len(jobs))
        self.total = sum(len(sites) for _, sites in jobs)
        self.queue, self.events = Queue(), Queue()
        for item in jobs:
            self.queue.put_nowait(item)
        self.cancel = threading.Event()
        self.failure = ""
        self.lock = threading.Lock()
        self.pace = {s: 0. for s in SITES}
        self.thread = threading.Thread(target=self._run, name="node-supervisor", daemon=True)

    def abort(self, message):
        with self.lock:
            if not self.failure:
                self.failure = message
            self.cancel.set()

    def send(self, node, site, r):
        if r["state"] != "cancelled":
            self.events.put((node.id, site, {**r, "at": timestamp()}))

    def _page(self, node, worker, site, offset):
        if self.cancel.wait(offset * .23):
            return
        for index in range(1 + int(self.retry)):
            with self.lock:
                now = time.monotonic()
                next_time = max(now, self.pace[site])
                self.pace[site] = next_time + .65
            if self.cancel.wait(next_time - now):
                return
            if not worker.is_owner():
                self.abort("临时端口归属发生变化，已停止检测。")
                return
            self.send(node, site, result("running", "正在重试" if index else "正在检测"))
            worker.diagnostic.begin(site)
            r = probe(worker.port, site, self.timeout, self.cancel,
                      on_port=lambda p: worker.diagnostic.register(site, p))
            if self.cancel.is_set():
                return
            if not worker.is_owner():
                self.abort("临时核心意外退出，已中止检测并保留上次结果。")
                return
            if site == "Gemini":
                _gemini_verdict(r)
            if len(r.get("checks", ())) <= 1:
                r = worker.diagnostic.enrich(site, r)
            elif r["state"] in RETRYABLE | {"socks", "tls"}:
                # A site-level log fact may describe a different concurrent endpoint.
                # Never overwrite the primary request with this unassigned observation.
                observation = worker.diagnostic.enrich(site, r)
                if observation.get("detail") != r["detail"]:
                    r["evidence"] += "；同站点连接记录（未定位到具体请求）" + observation["detail"]
            if index:
                r["detail"] += "（已重试）"
            if index or not self.retry or r["state"] not in RETRYABLE:
                break
            if self.cancel.wait(.65):
                return
        if (self.render_gemini and site == "Gemini" and r["state"] in {"ok", "partial", "unknown", "risk"}
                and all(c["state"] not in {"challenge", "auth", "blocked", "limited", "region"}
                        for c in r.get("checks", ()))):
            self._render(node, r)
        if not self.cancel.is_set():
            self.send(node, site, r)

    def _render(self, node, record):
        self.send(node, "Gemini", result("running", "等待匿名渲染复核"))
        while not self.cancel.is_set():
            if _BROWSER_SLOT.acquire(timeout=.1):
                break
        else:
            return
        try:
            if self.cancel.is_set():
                return
            self.send(node, "Gemini", result("running", "正在匿名渲染复核"))
            try:
                with Worker(self.guard, node.outbound, self.cancel, browser=True) as browser:
                    if not browser.is_owner():
                        self.abort("渲染端口归属发生变化，已停止检测。")
                        return
                    check = rendered_gemini(browser.port, min(24, max(12, self.timeout * 2)), self.cancel)
                    if self.cancel.is_set():
                        return
                    if not browser.is_owner():
                        self.abort("渲染核心意外退出，已停止检测。")
                        return
            except NodeError:
                check = dict(result("unknown", "无法启动独立渲染核心"),
                             phase="浏览器渲染", label="Gemini 匿名渲染")
        finally:
            _BROWSER_SLOT.release()
        record.setdefault("checks", []).append(check)
        record["evidence"] = record.get("evidence", "") + "；匿名渲染 " + check["detail"]
        record["ms"] = (record.get("ms") or 0) + (check.get("ms") or 0)
        if check["state"] == "region":
            _gemini_verdict(record)
        elif record["state"] in {"ok", "partial", "unknown", "risk"}:
            if check["state"] in {"challenge", "blocked", "auth", "limited"}:
                record.update(state=check["state"], detail=check["detail"], phase=check["phase"], code=None)
            elif record["state"] == "ok" and check["state"] != "ok":
                record.update(state="partial", detail="匿名预检通过，" + check["detail"], phase=check["phase"])
            elif record["state"] == "ok":
                record.update(detail="匿名预检及渲染通过，未测试登录或对话")

    def _node(self, node, sites):
        if node.error or not node.outbound or not safe_server(node.server, node.port):
            for site in sites:
                self.send(node, site, result("skipped", node.error or "不支持该地址或端口"))
            return
        try:
            with Worker(self.guard, node.outbound, self.cancel) as w:
                with ThreadPoolExecutor(max_workers=len(sites), thread_name_prefix="page") as pool:
                    tasks = [pool.submit(self._page, node, w, site, i) for i, site in enumerate(sites)]
                    for task in tasks:
                        task.result()
        except NodeError as exc:
            if not self.cancel.is_set():
                for site in sites:
                    self.send(node, site, result("error", str(exc)))

    def _worker(self):
        try:
            while not self.cancel.is_set():
                try:
                    node, sites = self.queue.get_nowait()
                except Empty:
                    break
                self._node(node, sites)
                self.cancel.wait(.18)
        except ProtectionError as exc:
            self.abort(str(exc))
        except Exception:
            self.abort("检测进程出现异常，已安全停止。")

    def _run(self):
        try:
            with ThreadPoolExecutor(max_workers=self.concurrency, thread_name_prefix="node") as pool:
                workers = [pool.submit(self._worker) for _ in range(self.concurrency)]
                while not all(t.done() for t in workers):
                    if self.cancel.wait(.7):
                        break
                    try:
                        self.guard.verify()
                    except ProtectionError as exc:
                        self.abort(str(exc))
                        break
                for future in workers:
                    future.result()
            self.guard.verify()
        except ProtectionError as exc:
            self.abort(str(exc))
        except Exception:
            self.abort("无法持续确认运行环境，已停止。")
        finally:
            self.events.put((None, None, self.failure))
