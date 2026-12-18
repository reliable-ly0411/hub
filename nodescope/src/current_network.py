"""Anonymous current-network check via the explicit v2rayN IPv4 loopback proxy.

This never starts a worker, reads candidate credentials, picks a node, or
writes probe results into the node table. It is not an isolation/owner test.
"""
import asyncio
import json
from pathlib import Path
import re
import ssl
import time

from probes import _tunnel, _Progress

SITES = {"Gemini": "gemini.google.com", "ChatGPT": "chatgpt.com",
         "GitHub": "api.github.com"}
_LOOPBACK = frozenset({"127.0.0.1", "0.0.0.0", "::", "[::]", "localhost"})
_PORTS = frozenset({"mixed", "socks", "http"})
_STATUS = re.compile(rb"HTTP/1\.[01] ([1-5][0-9]{2})(?:[ \r\n]|$)")


class NetworkCheckError(Exception):
    pass


def configured_proxy(root):
    """Derive proxy protocol/port only if GUI and generated configs agree."""
    try:
        root = Path(root)
        gui = json.loads((root / "guiConfigs/guiNConfig.json").read_text(encoding="utf-8-sig"))
        core = json.loads((root / "binConfigs/config.json").read_text(encoding="utf-8-sig"))
        gui_ports = {(x.get("LocalPort"), str(x.get("Protocol", "")).lower())
                     for x in gui["Inbound"] if isinstance(x, dict)}
        candidates = set()
        for entry in core["inbounds"]:
            port, proto, listener = (entry.get("port"), entry.get("protocol"), entry.get("listen"))
            if type(port) is not int or not 1 <= port <= 65535:
                continue
            if proto not in _PORTS or listener not in _LOOPBACK:
                continue
            if (port, proto) in gui_ports or (
                    proto == "mixed" and any((port, p) in gui_ports for p in _PORTS)):
                candidates.add((port, proto))
        if len(candidates) != 1:
            raise NetworkCheckError("无法唯一确认 v2rayN 的本机代理入口，未发送检测请求。")
        return candidates.pop()
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise NetworkCheckError("无法核对 v2rayN 的本机代理配置，未发送检测请求。") from exc


async def _http_connect(reader, writer, target):
    writer.write(f"CONNECT {target}:443 HTTP/1.1\r\nHost: {target}:443\r\n\r\n".encode("ascii"))
    await writer.drain()
    status = _STATUS.match(await reader.readuntil(b"\r\n\r\n"))
    if not status or status[1] != b"200":
        raise NetworkCheckError("本机代理未建立 CONNECT 隧道")


async def _head(port, protocol, target, context):
    reader, writer = await asyncio.open_connection("127.0.0.1", port, limit=16384)
    try:
        if protocol == "http":
            await _http_connect(reader, writer, target)
        else:
            # Both Xray mixed and SOCKS inbounds accept anonymous SOCKS5.
            await _tunnel(reader, writer, target, _Progress(None))
        await writer.start_tls(context, server_hostname=target)
        writer.write((f"HEAD / HTTP/1.1\r\nHost: {target}\r\n"
                      "User-Agent: NodeScope/2 CurrentNetwork\r\n"
                      "Connection: close\r\n\r\n").encode("ascii"))
        await writer.drain()
        status = _STATUS.match(await reader.readline())
        if not status:
            raise NetworkCheckError("目标未返回有效 HTTP 状态")
        return int(status[1])
    finally:
        writer.transport.abort()


async def _check(port, protocol, labels, timeout):
    # An explicit context ignores environment settings for TLS key logging.
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_default_certs()

    async def one(label):
        start = time.monotonic()
        try:
            code = await asyncio.wait_for(_head(port, protocol, SITES[label], context), timeout)
            return label, code, round((time.monotonic() - start) * 1000), ""
        except TimeoutError:
            return label, None, None, "请求超时"
        except ssl.SSLCertVerificationError:
            return label, None, None, "证书验证失败"
        except ssl.SSLError:
            return label, None, None, "TLS 握手失败"
        except (NetworkCheckError, OSError, ValueError, EOFError) as exc:
            return label, None, None, str(exc) if isinstance(exc, NetworkCheckError) else "代理连接或握手失败"
        except Exception:
            # Do not expose raw remote errors, addresses or response headers.
            return label, None, None, "代理连接或握手失败"

    return await asyncio.gather(*(one(label) for label in labels))


def current_network(root, labels, timeout=12):
    labels = tuple(dict.fromkeys(labels))
    if not labels or any(label not in SITES for label in labels):
        raise NetworkCheckError("请选择检测站点。")
    port, protocol = configured_proxy(root)
    return asyncio.run(_check(port, protocol, labels, max(4, min(20, int(timeout)))))


def summary(results):
    lines = []
    for label, code, elapsed, error in results:
        if code is None:
            lines.append(f"{label}：{error}")
        else:
            qualifier = "返回响应" if 200 <= code < 400 else "已连接，但网站未放行或服务异常"
            lines.append(f"{label}：{qualifier} · HTTP {code} · {elapsed} ms")
    return "\n".join(lines) + "\n\n仅检查当前网络，未登录，也不代表任一候选节点可用。"
