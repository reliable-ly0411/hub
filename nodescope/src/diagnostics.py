"""Reduce this worker's own log stream to a handful of fixed, non-sensitive facts.

No packet capture. No inspection of other processes or existing v2rayN logs.
Raw messages, peer names and addresses are never returned or stored.
"""
from collections import OrderedDict
import re
import threading

HOSTS = {"gemini.google.com": "Gemini", "chatgpt.com": "ChatGPT", "github.com": "GitHub"}
_SID = re.compile(r"\[(\d{1,20})\]")
_SOURCE = re.compile(r"127\.0\.0\.1:(\d{1,5})\b")
_SITE = re.compile(r"(?:tcp:|request to |destination |for )((?:gemini\.google\.com|chatgpt\.com|github\.com)):443\b")
# Ordered from most specific to least specific.
_RULES = (
    ("certificate", "节点 TLS", "节点证书已过期或尚未生效",
     ("certificate has expired", "certificate is not yet valid", "expired or is not yet valid")),
    ("certificate", "节点 TLS", "节点证书名称不匹配",
     ("certificate is valid for", "cannot validate certificate for", "certificate is not valid for")),
    ("certificate", "节点 TLS", "节点证书指纹不匹配",
     ("pinned certificate mismatch", "pinnedpeercertsha256", "unmatched pinned", "pin verification failed")),
    ("certificate", "节点 TLS", "节点证书验证失败",
     ("x509:", "failed to verify certificate", "unknown authority", "certificate verify failed", "bad certificate")),
    ("dns", "节点解析", "域名解析失败，找不到主机",
     ("no such host", "no such domain", "name or service not known", "nxdomain", "no address associated")),
    ("dns", "节点解析", "域名解析失败或上游 DNS 无响应",
     ("failed to lookup", "dns lookup failed", "server misbehaving", "dns: failed", "failed to resolve",
      "dns query failed", "temporary failure in name resolution")),
    ("proxy_auth", "节点认证", "节点拒绝认证",
     ("authentication failed", "invalid user", "invalid password", "invalid authentication", "unauthorized", "authentication rejected")),
    ("refused", "连接节点", "连接被对端拒绝",
     ("connection refused", "actively refused", "wsaeconnrefused", "connectex: 10061")),
    ("unreachable", "连接节点", "网络或主机不可达",
     ("network is unreachable", "host is unreachable", "network unreachable", "no route to host",
      "unreachable network", "unreachable host", "wsaenetunreach", "wsaehostunreach")),
    ("transport", "节点 WebSocket", "WebSocket 握手失败",
     ("websocket: bad handshake", "invalid websocket handshake", "websocket handshake failed")),
    ("tls", "节点 TLS", "节点 TLS 握手失败",
     ("tls: handshake failure", "tls handshake failed", "tls: first record", "remote error: tls:", "tls: failed")),
    ("reset", "节点传输", "对端重置或强制关闭连接",
     ("connection reset", "forcibly closed", "wsaeconnreset", "connection was aborted by")),
    ("timeout", "节点传输", "临时核心连接或等待超时",
     ("i/o timeout", "context deadline exceeded", "no recent network activity", "operation timed out",
      "connection timed out", "did not properly respond", "failed to respond")),
    ("transport", "节点传输", "无法建立节点传输通道",
     ("failed to dial websocket", "failed to find an available destination", "failed to dial to",
      "no available address", "failed to connect to server", "failed to get a connection to the server")),
    ("eof", "节点传输", "对端提前关闭连接", ("unexpected eof", " > eof", ": eof")),
)


def classify_line(line):
    text = line.lower()
    if "lookup " in text and ("timeout" in text or "deadline exceeded" in text):
        return -1, "dns", "节点解析", "DNS 查询超时"
    for i, (state, phase, detail, needles) in enumerate(_RULES):
        if any(token in text for token in needles):
            return i, state, phase, detail
    return None


class Diagnostics:
    def __init__(self):
        self._lock = threading.Lock()
        self._ids = OrderedDict()
        self._ports = {}
        self._facts = {}
        self._version = {}
        self._ready = {s: threading.Event() for s in HOSTS.values()}
        self._reader = None

    def register(self, site, port):
        with self._lock:
            self._ports[int(port)] = site

    def begin(self, site):
        with self._lock:
            self._version[site] = self._version.get(site, 0) + 1
            self._facts.pop(site, None)
            self._ready[site].clear()

    def feed(self, line):
        text = line.lower()
        ref = _SID.search(text)
        site = _SITE.search(text)
        client = _SOURCE.search(text)
        with self._lock:
            sid = ref.group(1) if ref else None
            label = self._ports.get(int(client.group(1))) if client else None
            if not label and site:
                label = HOSTS[site.group(1)]
            if label:
                if sid and sid not in self._ids:
                    self._ids[sid] = (label, self._version.get(label, 0))
                    if len(self._ids) > 64:
                        self._ids.popitem(last=False)
            elif sid:
                label = self._ids.get(sid, (None, 0))[0]
            if not label:
                return
            if sid and self._ids[sid] != (label, self._version.get(label, 0)):
                return
            fact = classify_line(text)
            if fact and fact[0] < self._facts.get(label, (999,))[0]:
                self._facts[label] = fact
                self._ready[label].set()

    def _consume(self, stream):
        try:
            with stream:
                for line in iter(lambda: stream.readline(32768), b""):
                    self.feed(line.decode("utf-8", "ignore"))
        except (ValueError, OSError):
            pass

    def start(self, stream):
        self._reader = threading.Thread(target=self._consume, args=(stream,), name="worker-log", daemon=True)
        self._reader.start()

    def finish(self):
        if self._reader:
            self._reader.join(.45)

    def enrich(self, site, record):
        r = dict(record)
        if r.get("code") is not None or r["state"] not in {
                "network", "timeout", "socks", "reset", "eof", "tls", "unreachable", "refused", "transport"}:
            return r
        self._ready[site].wait(.12)
        with self._lock:
            fact = self._facts.get(site)
        if fact:
            _, state, phase, detail = fact
            if state == "eof" and r["state"] not in {"network", "socks", "eof"}:
                return r
            r.update(state=state, phase=phase, detail=detail,
                     evidence="临时 Xray 同次连接记录。探测端记录为" + r["detail"])
        return r
