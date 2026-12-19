"""Anonymous page probes. Every socket connects to the supplied loopback SOCKS port."""
import asyncio
import errno
from functools import cache
import html
import json
import re
import socket
import ssl
import threading
import time
import zlib
from urllib.parse import parse_qs, urljoin, urlsplit

SITE_HOSTS = {"Gemini": "gemini.google.com", "ChatGPT": "chatgpt.com", "GitHub": "github.com"}
SITES = tuple(SITE_HOSTS)
_API = "api.openai.com"
PROBE_HOSTS = (*SITE_HOSTS.values(), _API)
_TRACE = "/cdn-cgi/trace"
_COOKIE = "/compliance/cookie_requirements"
_AUX = {
    "Gemini": (("应用入口", "/app"),),
    "ChatGPT": (("边缘节点地区", _TRACE), ("OpenAI 合规接口", _COOKIE)),
}
_LIMIT = 64 * 1024


class TLSSetupError(Exception):
    """仅携带可显示的本地错误类别和代码。"""


def tls_detail(exc, message="TLS 握手失败"):
    # 不输出服务器返回的文本、证书名称或用户路径。
    reason = getattr(exc, "reason", None)
    if reason and re.fullmatch(r"[A-Z0-9_]+", reason):
        return f"{message}（{reason}）"
    if getattr(exc, "winerror", None):
        return f"{message}（WinError {exc.winerror}）"
    if getattr(exc, "errno", None):
        return f"{message}（{type(exc).__name__} {exc.errno}）"
    return message


@cache
def tls_context():
    # 两条检测路径共享系统信任链。仅缓存成功的初始化，失败时不建连，允许重试。
    try:
        return ssl.create_default_context()
    except (OSError, ValueError) as exc:
        raise TLSSetupError(tls_detail(exc, "本机 TLS 或信任库初始化失败")) from exc


class _Progress:
    def __init__(self, on_port):
        self.on_port = on_port
        self.phase = "准备检测"
        self.code = None
        self.region = ""
        self.path = "/"


class _ProtocolError(Exception):
    def __init__(self, state="unknown", detail="HTTP 响应格式异常"):
        self.state, self.detail = state, detail


_REP = {
    1: ("socks", "代理报告一般故障，具体原因未知"),
    2: ("socks", "代理规则拒绝连接"),
    3: ("unreachable", "代理报告网络不可达"),
    4: ("unreachable", "代理报告主机不可达"),
    5: ("refused", "代理报告连接被拒绝"),
    6: ("timeout", "代理报告生存时间 TTL 已耗尽"),
    7: ("socks", "代理不支持 CONNECT 命令"),
    8: ("socks", "代理不支持域名地址类型"),
}


async def _tunnel(reader, writer, host, progress):
    progress.phase = "SOCKS5 握手"
    writer.write(b"\x05\x01\x00")
    version, method = await reader.readexactly(2)
    if version != 5:
        raise _ProtocolError("socks", "本机代理返回的协议版本异常")
    if method:
        raise _ProtocolError("proxy_auth", "本机代理未接受免认证连接")
    progress.phase = "SOCKS5 建立隧道"
    name = host.encode("ascii")
    writer.write(b"\x05\x01\x00\x03" + bytes([len(name)]) + name + b"\x01\xbb")
    reply = await reader.readexactly(4)
    if reply[0] != 5 or reply[2] != 0:
        raise _ProtocolError("socks", "代理连接响应格式错误")
    if reply[1]:
        state, reason = _REP.get(reply[1], ("socks", "未知代理错误"))
        raise _ProtocolError(state, f"{reason}（REP 0x{reply[1]:02X}）")
    size = {1: 4, 4: 16}.get(reply[3])
    if reply[3] == 3:
        size = (await reader.readexactly(1))[0]
    if not size:
        raise _ProtocolError("socks", "代理返回无效绑定地址")
    await reader.readexactly(size + 2)


async def _body(reader, headers, *, gemini_app=False):
    # The anonymous /app bootstrap can put its country hint after ~830 KiB of CSS.
    # Keep the other requests small, and cap both compressed input and decoded output.
    limit = 512 * 1024 if gemini_app else _LIMIT
    data = bytearray()
    if "chunked" in headers.get("transfer-encoding", "").lower():
        for _ in range(512):
            line = await reader.readline()
            if not line:
                raise EOFError
            n = line.split(b";", 1)[0].strip()
            if len(line) > 1024 or not re.fullmatch(rb"[0-9A-Fa-f]{1,16}", n):
                raise _ProtocolError
            size = int(n, 16)
            if not size:
                break
            data.extend(await reader.readexactly(min(size, limit - len(data))))
            if len(data) == limit:
                break
            if await reader.readexactly(2) != b"\r\n":
                raise _ProtocolError
    elif "content-length" in headers:
        n = headers["content-length"]
        if not re.fullmatch(r"[0-9]{1,18}", n):
            raise _ProtocolError
        data = await reader.readexactly(min(int(n), limit))
    else:
        while len(data) < limit:
            part = await reader.read(limit - len(data))
            if not part:
                break
            data.extend(part)
    encoding = headers.get("content-encoding", "identity").lower()
    if encoding == "gzip":
        data = zlib.decompressobj(31).decompress(data, 2 * 1024 * 1024 if gemini_app else 192 * 1024)
    elif encoding != "identity":
        return ""
    return data.decode("utf-8", "replace").lower()


async def _request(port, host, path, progress):
    progress.phase = "本机 TLS 初始化"
    context = tls_context()
    # A preconnected numeric IPv4 socket avoids both host lookup and proxy discovery.
    progress.phase = "连接本机代理"
    progress.code = None
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setblocking(False)
    try:
        await asyncio.get_running_loop().sock_connect(sock, ("127.0.0.1", port))
        if progress.on_port is not None:
            progress.on_port(sock.getsockname()[1])
        reader, writer = await asyncio.open_connection(sock=sock)
    except BaseException:
        sock.close()
        raise
    transport = writer.transport
    try:
        await _tunnel(reader, writer, host, progress)
        progress.phase = "远端 TLS 握手"
        await writer.start_tls(context, server_hostname=host)
        progress.phase = "发送 HTTP 请求"
        accept = {_COOKIE: "application/json", _TRACE: "text/plain"}.get(path, "text/html,application/xhtml+xml")
        writer.write((f"GET {path} HTTP/1.1\r\nHost: {host}\r\n"
                      "User-Agent: Mozilla/5.0 (compatible; PageProbe/1.0)\r\n"
                      f"Accept: {accept}\r\n"
                      "Accept-Language: en-US,en;q=0.8\r\nAccept-Encoding: gzip\r\n"
                      "Connection: close\r\n\r\n").encode("ascii"))
        await writer.drain()
        progress.phase = "等待 HTTP 首字节"
        first = await reader.readexactly(1)
        progress.phase = "读取 HTTP 响应头"
        raw = first + await reader.readuntil(b"\r\n\r\n")
        status, *fields = raw.decode("latin-1").split("\r\n")
        match = re.match(r"HTTP/1\.[01] ([1-5][0-9]{2})(?: |$)", status)
        if not match:
            raise _ProtocolError
        code = int(match[1])
        progress.code = code
        headers = {}
        for field in fields:
            key, _, value = field.partition(":")
            headers[key.lower()] = value.strip()
        progress.phase = "读取 HTTP 正文"
        body = "" if code in (301, 302, 303, 307, 308, 204, 304) else await _body(
            reader, headers, gemini_app=host == SITE_HOSTS["Gemini"] and progress.path == "/app")
        return code, headers, body
    finally:
        # Never wait for a remote close_notify when the time budget has expired.
        writer.transport.abort()
        transport.abort()


def _classify(site, code, headers, body):
    body = body.strip().lower()
    if body.startswith(("{", "[")):
        try:
            response = json.loads(body)
            fields = []
            if isinstance(response, dict):
                for item in (response, response.get("error"), response.get("detail")):
                    if isinstance(item, dict):
                        fields.extend(item[key] for key in ("code", "type", "message", "error", "detail")
                                      if isinstance(item.get(key), str))
            body = " ".join(fields)
        except (ValueError, RecursionError):
            body = ""
    # Ignore embedded translation dictionaries, including a truncated final script.
    body = re.sub(r"<script\b.*?(?:</script\s*>|\Z)", " ", body, flags=re.S)
    body = " ".join(html.unescape(body).split())
    if (code == 429 or (code == 403 and headers.get("x-ratelimit-remaining") == "0")
            or any(x in body for x in ("<title>too many requests", "rate limit exceeded",
                                        "rate_limit_exceeded", "请求过于频繁", "请求次数过多"))):
        return "limited", "请求过于频繁"
    if (headers.get("cf-mitigated", "").lower() == "challenge"
            or any(x in body for x in ("<title>just a moment", "verify you are human",
                                       "checking your browser", "our systems have detected unusual traffic",
                                       "请验证您是真人", "请验证您是人类", "正在验证您是否是真人",
                                       "检测到异常流量", "verify that you are human",
                                       "confirm you are human", "<title>attention required!"))):
        return "challenge", "需要浏览器验证"
    if any(x in body for x in ("unsupported_country_region_territory",
                               "unsupported_country", "unsupported_region",
                               "country, region, or territory not supported",
                               "not available in your location", "unavailable in your region",
                               "not supported in your country", "not supported in your region",
                               "not yet available in your country", "not yet available in your region",
                               "isn’t available in your region", "isn't available in your region",
                               "isn't currently supported in your country",
                               "isn’t currently supported in your country",
                               "尚不支持您所在的国家", "您所在的地区暂不支持", "您所在的地区不可用",
                               "在您所在的国家或地区不可用", "暂未在您所在的地区推出",
                               "暂不向您所在的国家或地区开放", "不支持您所在的国家或地区",
                               "not available in your country", "not available in your region",
                               "isn’t available in your country", "isn't available in your country",
                               "not currently supported in your country", "您所在的国家或地区暂不支持")):
        return "region", "页面明确提示地区受限"
    if 500 <= code <= 599:
        return "server", "站点或上游网关返回服务错误"
    if code == 407:
        return "proxy_auth", "HTTP 响应要求代理认证"
    if (code == 401 or re.search(r"<title[^>]*>\s*(sign in|log in|login|登录)\b", body)
            or any(x in body for x in ("authentication_required", "you must sign in to continue",
                                        "you must log in to continue", "需要登录才能继续", "请先登录后再继续"))):
        return "auth", "已到达登录页或需身份验证"
    if code in (403, 451) or "<title>access denied" in body:
        if site == "ChatGPT" and "unable to load" in body and "vpn" in body:
            return "blocked", "ChatGPT 提示无法加载并提及 VPN，拒绝原因未确认"
        if "unable to load" in body:
            return "blocked", "站点提示无法加载，未明确原因"
        return "blocked", "访问被拒绝，原因未确认"
    if 200 <= code < 300:
        title = re.search(r"<title\b[^>]*>([^<]{1,512})</title>", body)
        if (site == "Gemini" and not title
                and re.search(r"""<base\s+href=["']https://gemini\.google\.com/["']""", body)
                and re.search(r"""<meta\s+property=["']og:site_name["']\s+content=["']gemini["']""", body)
                and re.search(r"""<meta\s+name=["']application-name["']\s+content=["']gemini["']""", body)):
            return "ok", "已识别 Gemini 公开页面的站点和应用标识"
        if title and site.lower() in title[1] and not re.search(
                r"error|unavailable|unusual traffic|access denied|not found|blocked|not available|出错", title[1]):
            return "ok", "已识别公开页面"
    return "unknown", "响应未能确认正常页面"


def _gemini_redirect(target):
    if target.scheme != "https":
        return None
    host = target.netloc.lower().removesuffix(":443")
    path = target.path.lower().rstrip("/")
    if host == "accounts.google.com":
        return "auth", "跳转到 Google 登录服务"
    if host in ("www.google.com", "sorry.google.com") and path in ("/sorry", "/sorry/index"):
        return "challenge", "Google 要求进行异常流量验证"
    if host != SITE_HOSTS["Gemini"]:
        return None
    args = parse_qs(target.query.lower(), max_num_fields=128)
    reasons = [v for key in ("reason", "error", "error_code", "code") for v in args.get(key, ())]
    if (path in ("/unsupported-country", "/unsupported-region", "/unavailable-in-your-country")
            or any(v in ("unsupported_country", "unsupported_region", "country_not_supported",
                         "region_not_supported", "unsupported_country_region_territory") for v in reasons)):
        return "region", "Gemini 跳转明确提示所在地区不受支持"
    if path in ("/unsupported", "/unavailable"):
        return "blocked", "Gemini 跳转至不可用页面，原因未确认"
    if path in ("/signin", "/login"):
        return "auth", "跳转到登录页"


def classify_rendered_gemini(text, url=""):
    """Classify visible text only. No URL, account data or page excerpts leave this function."""
    try:
        redirect = _gemini_redirect(urlsplit(url))
    except ValueError:
        redirect = None
    if redirect:
        return redirect
    visible = " ".join(text[:192 * 1024].lower().replace("’", "'").split())
    state, detail = _classify("Gemini", 200, {}, visible)
    if state not in ("unknown", "ok"):
        return state, detail
    if re.search(r"(?:gemini |it )?(?:isn't|is not|not) (?:currently |yet )?(?:available|supported)"
                 r" (?:in |for )(?:your |this )(?:country|region|location|area)|"
                 r"(?:您|你)所在的?(?:国家或地区|地区|国家|区域)(?:目前|暂时|暂|尚|还)?(?:不支持|不可用|无法使用|不提供)|"
                 r"(?:尚未|暂未|暂不|无法)在(?:您|你)所在的?(?:国家|地区|区域)", visible):
        return "region", "Gemini 页面明确提示所在地区不可用"
    if any(s in visible for s in ("sign in to use gemini", "sign in to continue", "登录后即可使用 gemini",
                                  "请登录以继续", "登录后才能使用 gemini", "请先登录才能访问",
                                  "you need to sign in", "sign in to access gemini", "请登录后访问")):
        return "auth", "Gemini 提示需要登录"
    if any(s in visible for s in ("gemini isn't available", "gemini is unavailable", "无法使用 gemini",
                                  "gemini 暂不可用", "gemini 目前不可用")):
        return "blocked", "Gemini 提示不可用，原因未确认"
    if "gemini" in visible and any(s in visible for s in (
            "ask gemini", "meet gemini", "chat with gemini", "how can i help", "try gemini",
            "向 gemini 提问", "与 gemini 对话", "试用 gemini", "了解 gemini", "我能帮你")):
        return "ok", "已识别 Gemini 匿名页面，未测试对话"
    return "unknown", "可见文字不足以确认 Gemini 页面状态"


def _endpoint(site, progress, code, headers, body):
    path = progress.path
    if path == _TRACE and code == 200:
        loc = re.findall(r"(?im)^loc=([a-z]{2})\r?$", body)
        if len(loc) == 1 and re.search(r"(?im)^h=chatgpt\.com\r?$", body):
            progress.region = loc[0].upper()
            return "ok", "边缘节点识别地区 " + progress.region + "，仅供参考"
    if site == "Gemini":
        # Locale/language, country lists and script dictionaries aren't location signals.
        markers = set(re.findall(r',2,1,200,"([a-z]{3})"', body.lower()))
        if len(markers) == 1:
            progress.region = next(iter(markers)).upper()
        elif not markers:
            marker = re.search(r'(?i)<meta\s+name=["\']geo\.region["\']\s+content=["\']([a-z]{2})["\']', body)
            if marker:
                progress.region = marker[1].upper()
    result = _classify(site, code, headers, body)
    if path not in (_TRACE, _COOKIE) or result[0] not in ("unknown", "ok"):
        return result
    if path == _COOKIE and code == 200:
        try:
            obj = json.loads(body)
        except (ValueError, RecursionError):
            obj = None
        if (isinstance(obj, dict) and "error" not in obj
                and any(isinstance(obj.get(key), bool) for key in (
                    "require_cookie_consent", "cookie_consent_required", "requires_cookie_consent",
                    "is_cookie_consent_required", "is_cookie_consent_needed"))):
            return "ok", "收到 Cookie 合规信息，未测试对话"
    return "unknown", "辅助接口响应格式未确认"


async def _visit(port, site, progress):
    path = progress.path
    host = _API if path == _COOKIE else SITE_HOSTS[site]
    for _ in range(4):
        code, headers, body = await _request(port, host, path, progress)
        progress.phase = "站点响应"
        if code not in (301, 302, 303, 307, 308):
            return (*_endpoint(site, progress, code, headers, body), code)
        location = headers.get("location", "")
        if not location or re.search(r"[^!-~]|\\", location):
            break
        target = urlsplit(urljoin(f"https://{host}{path}", location))
        if site == "Gemini":
            redirect = _gemini_redirect(target)
            if redirect:
                return *redirect, code
        if target.scheme != "https" or target.netloc.lower() not in (host, host + ":443"):
            if target.scheme == "https" and target.netloc.lower() in {
                    "Gemini": ("accounts.google.com",), "ChatGPT": ("auth.openai.com",),
                    "GitHub": ()}[site]:
                return "auth", "跳转到登录服务", code
            break
        if re.match(r"^/(login|signin|auth/login|session/new)(/|$)", target.path.lower()):
            return "auth", "跳转到登录页", code
        if progress.path in (_TRACE, _COOKIE):
            break
        path = (target.path or "/") + ("?" + target.query if target.query else "")
    return "unknown", "跳转目标或次数超出范围", code


async def _bounded(port, site, deadline, cancel, progress):
    task = asyncio.create_task(_visit(port, site, progress))
    try:
        while True:
            if cancel.is_set():
                return "cancelled", "已取消", None
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return "timeout", progress.phase + "超时", progress.code
            if task.done():
                return task.result()
            await asyncio.wait([task], timeout=min(0.05, remaining))
    finally:
        if not task.done():
            task.cancel()
        await asyncio.gather(task, return_exceptions=True)


def certificate_detail(exc):
    number = getattr(exc, "verify_code", None)
    message = str(getattr(exc, "verify_message", exc)).lower()
    reason = _certificate_reason(number, message)
    return f"{reason}（verify_code={number}）" if number is not None else reason


def _certificate_reason(number, message):
    if number == 10 or "expired" in message:
        return "证书已过期，请核对系统时间"
    if number == 9 or "not yet valid" in message:
        return "证书尚未生效，请核对系统时间"
    if number == 62 or "hostname mismatch" in message:
        return "证书与站点主机名不符"
    if number in (2, 18, 19, 20, 21, 27) or "self-signed" in message:
        return "证书链不受信任或缺少签发证书"
    return "证书校验失败"


async def _check(port, site, deadline, cancel, on_port, path):
    start = time.monotonic()
    progress = _Progress(on_port)
    progress.path = path
    code = None
    try:
        if cancel.is_set():
            state, detail = "cancelled", "已取消"
        elif site not in SITE_HOSTS or type(port) is not int or not 1 <= port <= 65535:
            state, detail = "unknown", "检测参数无效"
        elif not start < deadline < float("inf"):
            state, detail = "timeout", "检测超时"
        else:
            state, detail, code = await _bounded(port, site, deadline, cancel, progress)
    except TLSSetupError as exc:
        state, detail = "tls", str(exc)
    except ssl.SSLCertVerificationError as exc:
        state, detail = "certificate", certificate_detail(exc)
    except (ssl.SSLEOFError, EOFError):
        state, detail = "eof", progress.phase + "时连接提前关闭"
    except ssl.SSLError as exc:
        state, detail = "tls", tls_detail(exc)
    except TimeoutError:
        state, detail = "timeout", progress.phase + "超时"
    except ConnectionRefusedError:
        state, detail = "refused", progress.phase + "时连接被拒绝"
    except ConnectionResetError:
        state, detail = "reset", progress.phase + "时连接被重置"
    except (ConnectionAbortedError, BrokenPipeError):
        state, detail = "transport", progress.phase + "时连接中断"
    except _ProtocolError as exc:
        state, detail = exc.state, exc.detail
    except OSError as exc:
        if exc.errno in (errno.ENETUNREACH, errno.EHOSTUNREACH, 10051, 10065):
            state, detail = "unreachable", "网络或主机不可达"
        else:
            state, detail = "network", progress.phase + "时发生网络异常"
    except (ValueError, asyncio.LimitOverrunError, zlib.error):
        state, detail = "unknown", "响应格式异常"
    record = {"state": state, "ms": round((time.monotonic() - start) * 1000),
              "code": code if code is not None else progress.code, "detail": detail, "phase": progress.phase}
    if state == "challenge" and detail.startswith("Google"):
        record["evidence"] = "站点跳转至 www.google.com/sorry/ 验证页，未跟随外站跳转"
    elif state == "region":
        record["evidence"] = "响应正文或服务错误码明确提示所在国家或地区不受支持"
    elif state == "blocked":
        record["evidence"] = "未匹配明确的地区限制提示，无法确认限制原因"
    elif state in ("reset", "eof", "timeout") and progress.phase == "远端 TLS 握手":
        record["evidence"] = "SOCKS5 已接受请求，未收到完整网站响应，无法据此判断地区限制"
    return record, progress.region


def probe(port: int, site: str, timeout: float, cancel: threading.Event, *, on_port=None) -> dict:
    """Single public page, including safe same-site redirects."""
    return asyncio.run(_check(port, site, time.monotonic() + timeout, cancel, on_port, "/"))[0]


async def _joint(port, site, start, timeout, cancel, on_port):
    spec = (("首页", "/"), *_AUX.get(site, ()))
    # The event loop serializes synchronous on_port calls even for concurrent requests.
    results = await asyncio.gather(*(
        _check(port, site, start + timeout, cancel, on_port, path) for _, path in spec))
    checks = [dict(record, label=label) for (label, _), (record, _) in zip(spec, results)]
    regions = {region for _, region in results if region}
    primary = checks[0]
    overall = dict(primary)
    overall.pop("label")
    if cancel.is_set() or any(item["state"] == "cancelled" for item in checks):
        overall.update(state="cancelled", detail="已取消")
    elif primary["state"] == "ok":
        failed = [item for item in checks[1:] if item["state"] != "ok"]
        if failed:
            overall.update(state="partial", phase="联合预检",
                           detail="首页可达，" + "，".join(item["label"] + "：" + item["detail"] for item in failed))
        elif len(checks) > 1:
            overall.update(phase="联合预检", detail="匿名预检通过，未测试登录或对话")
    evidence = "；".join(item["label"] + (f' HTTP {item["code"]}' if item["code"] else "")
                         + " " + item["detail"] for item in checks)
    if len(regions) > 1:
        evidence += "；页面地区信息不一致"
    elif regions and site == "Gemini":
        evidence += "；页面地区标记 " + next(iter(regions)) + " 仅供参考"
    if site == "Gemini" and overall["state"] == "ok":
        # A hint is not a denial. Use only a short, dated list of known caveats.
        # https://support.google.com/gemini/answer/13575153?hl=en (2026-12-17)
        country = next(iter(regions)) if len(regions) == 1 else ""
        if country in ("CHN", "CN"):
            overall.update(state="risk", phase="地区线索",
                           detail="匿名页地区指向中国大陆，Google 列为仅 Workspace，个人版有受限风险")
        elif country in {"RUS", "RU", "IRN", "IR", "PRK", "KP", "CUB", "CU", "SYR", "SY", "BLR", "BY", "AFG", "AF"}:
            overall.update(state="risk", phase="地区线索",
                           detail=f"匿名页地区 {country} 未列于 Google 网页版支持清单，实际可用性待确认")
        elif not country:
            overall.update(state="partial", phase="地区线索",
                           detail="页面可达，但未读到可靠的单一地区标记，地区资格待确认")
        else:
            overall.update(detail=f"匿名页地区标记 {country}，未见明确拒绝，未测试登录或对话")
    if site == "ChatGPT":
        evidence += "；合规接口仅反映该接口，不能据此判断对话可用性"
        if any(c["state"] == "region" for c in checks[1:]):
            overall["detail"] += "。辅助接口明确提示地区限制，请查看分项"
    overall.update(ms=round((time.monotonic() - start) * 1000), checks=checks,
                   evidence=evidence, region=next(iter(regions)) if len(regions) == 1 else "")
    return overall


def joint_probe(port: int, site: str, timeout: float, cancel: threading.Event, *, on_port=None) -> dict:
    """Parallel anonymous endpoint checks under one shared deadline."""
    return asyncio.run(_joint(port, site, time.monotonic(), timeout, cancel, on_port))
