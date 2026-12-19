import asyncio
import gzip
from pathlib import Path
import socket
import ssl
import sys
import threading
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import probes


class ProbeTests(unittest.TestCase):
    def setUp(self):
        self.cancel = threading.Event()

    def test_classification(self):
        for code, body, state in [
            (200, "<title>GitHub</title>Sign in", "ok"),
            (200, "<title>GitHub</title><script>not available in your country", "ok"),
            (200, "<title>Sign in to GitHub</title>", "auth"),
            (200, "<title>Just a moment...</title>", "challenge"),
            (200, "<title>Welcome</title>", "unknown"),
            (403, "", "blocked"),
            (403, "unsupported_country_region_territory", "region"),
            (429, "", "limited"), (401, "", "auth"), (503, "", "server")
        ]:
            with self.subTest(code=code, body=body):
                self.assertEqual(probes._classify("GitHub", code, {}, body.lower())[0], state)
        self.assertEqual(probes._classify("ChatGPT", 403, {"cf-mitigated": "challenge"}, "")[0], "challenge")

    def test_redirects(self):
        for location, state in [("https://accounts.google.com/signin", "auth"),
                                ("https://www.google.com/sorry/index?continue=secret", "challenge"),
                                ("https://www.google.com.example.org/sorry/index?continue=secret", "unknown"),
                                ("http://gemini.google.com/", "unknown"),
                                ("//evil.invalid/?secret", "unknown"),
                                ("https://gemini.google.com@evil.invalid/", "unknown"),
                                ("/app?secret", "ok")]:
            with patch.object(probes, "_request", side_effect=[
                    (302, {"location": location}, ""), (200, {}, "<title>gemini</title>")]) as req:
                result = probes.probe(10001, "Gemini", 2, self.cancel)
                self.assertEqual(result["state"], state)
                self.assertNotIn("secret", str(result))
                self.assertEqual(req.await_count, 2 if state == "ok" else 1)
        with patch.object(probes, "_request", return_value=(302, {"location": "/"}, "")) as req:
            self.assertEqual(probes.probe(10001, "Gemini", 2, self.cancel)["state"], "unknown")
            self.assertEqual(req.await_count, 4)

    def test_tls_setup_failure_is_local_and_retryable(self):
        probes.tls_context.cache_clear()
        with patch("ssl.create_default_context", side_effect=ssl.SSLError(1, "secret")), \
                patch("probes.asyncio.open_connection") as connect:
            result = probes.probe(10001, "GitHub", 2, self.cancel)
            self.assertEqual(result["state"], "tls")
            self.assertEqual(result["phase"], "本机 TLS 初始化")
            self.assertIn("SSLError 1", result["detail"])
            self.assertNotIn("secret", str(result))
            connect.assert_not_called()
        self.assertTrue(probes.tls_context().check_hostname)

    def test_tls(self):
        self.assertTrue(probes.tls_context().check_hostname)
        self.assertEqual(probes.tls_context().verify_mode, ssl.CERT_REQUIRED)
        with patch.object(probes, "_request", side_effect=ssl.SSLCertVerificationError("secret")):
            result = probes.probe(10001, "ChatGPT", 2, self.cancel)
            self.assertEqual(result["state"], "certificate")
            self.assertNotIn("secret", str(result))

    def test_bounded_chunked_gzip(self):
        async def read():
            reader = asyncio.StreamReader()
            data = gzip.compress(b"a" * (probes._LIMIT * 2))
            reader.feed_data(b"%x\r\n" % len(data) + data + b"\r\n0\r\n\r\n")
            reader.feed_eof()
            return await probes._body(reader, {"transfer-encoding": "chunked", "content-encoding": "gzip"})
        self.assertEqual(len(asyncio.run(read())), probes._LIMIT * 2)

    def test_restrictions(self):
        for code, body, expected in [
            (403, '{"error":{"code":"unsupported_country_region_territory"}}', "region"),
            (403, '{"translations":{"error":"unsupported_country"}}', "blocked"),
            (403, '<script>unsupported_country</script>Forbidden', "blocked"),
            (451, "", "blocked"), (503, "Gateway Error", "server"),
            (403, "您所在的地区暂不支持", "region"),
            (200, "请验证您是人类", "challenge"), (403, "请求过于频繁", "limited"),
            (200, "需要登录才能继续", "auth"),
            (200, '<base href="https://gemini.google.com/"><meta property="og:site_name" content="Gemini">'
                  '<meta name="application-name" content="Gemini">', "ok")
        ]:
            self.assertEqual(probes._classify("Gemini", code, {}, body)[0], expected)
        state, detail = probes._classify("ChatGPT", 403, {}, "Unable to load site. Check VPN")
        self.assertEqual(state, "blocked")
        self.assertIn("VPN", detail)

    def test_reply_codes(self):
        class Writer:
            def write(self, data):
                pass
        async def simulate(reply):
            reader = asyncio.StreamReader()
            reader.feed_data(b"\x05\x00\x05" + bytes([reply, 0, 1]))
            reader.feed_eof()
            await probes._tunnel(reader, Writer(), "github.com", probes._Progress(None))
        for rep, state in enumerate(("socks", "socks", "unreachable", "unreachable",
                                     "refused", "timeout", "socks", "socks", "socks"), 1):
            with self.assertRaises(probes._ProtocolError) as ctx:
                asyncio.run(simulate(rep))
            self.assertEqual(ctx.exception.state, state)
            self.assertIn(f"0x{rep:02X}", ctx.exception.detail)

    def test_failures(self):
        for exc, state in [(ConnectionRefusedError(), "refused"), (ConnectionResetError(), "reset"),
                           (ssl.SSLError(), "tls"), (EOFError(), "eof")]:
            with patch.object(probes, "_request", side_effect=exc):
                self.assertEqual(probes.probe(10001, "GitHub", 1, self.cancel)["state"], state)
        for number, reason in [(10, "过期"), (62, "主机名"), (20, "不受信任")]:
            exc = ssl.SSLCertVerificationError()
            exc.verify_code = number
            self.assertIn(reason, probes.certificate_detail(exc))

    def test_stage_timeout(self):
        for phase in ("远端 TLS 握手", "等待 HTTP 首字节", "读取 HTTP 正文"):
            async def stall(port, host, path, progress):
                progress.phase = phase
                if phase == "读取 HTTP 正文":
                    progress.code = 403
                await asyncio.sleep(2)
            with patch.object(probes, "_request", side_effect=stall):
                result = probes.probe(10001, "GitHub", 0.08, self.cancel)
                self.assertEqual(result["state"], "timeout")
                self.assertIn(phase, result["detail"])
                if phase == "读取 HTTP 正文":
                    self.assertEqual(result["code"], 403)

    def test_socks_wire(self):
        for mode in ("success", "timeout", "cancelled", "proxy_auth"):
            observed = []
            ports = []
            def serve():
                with server.accept()[0] as conn:
                    remote_port.append(conn.getpeername()[1])
                    conn.settimeout(2)
                    with conn.makefile("rb") as stream:
                        observed.append(stream.read(3))
                        if mode in ("cancelled", "timeout"):
                            if mode == "cancelled":
                                self.cancel.set()
                            observed.append(stream.read(1))
                            return
                        if mode == "proxy_auth":
                            conn.sendall(b"\x05\xff")
                            return
                        conn.sendall(b"\x05\x00")
                        observed.append(stream.read(17))
                        conn.sendall(b"\x05\x00\x00\x01" + bytes(6))
                        observed.append(stream.readline())
                        while stream.readline() not in (b"", b"\r\n"):
                            pass
                        conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 21\r\n\r\n<title>GitHub</title>")
            self.cancel.clear()
            with socket.socket() as server, patch("socket.getaddrinfo", side_effect=AssertionError), patch.object(
                    asyncio.StreamWriter, "start_tls", return_value=None) as tls:
                server.bind(("127.0.0.1", 0))
                server.listen()
                server.settimeout(3)
                remote_port = []
                worker = threading.Thread(target=serve, daemon=True)
                worker.start()
                started = time.monotonic()
                result = probes.probe(server.getsockname()[1], "GitHub", 0.25 if mode == "timeout" else 3,
                                      self.cancel, on_port=ports.append)
                worker.join(1)
                self.assertEqual(ports, remote_port)
                self.assertFalse(worker.is_alive())
                self.assertLess(time.monotonic() - started, 1.5)
                self.assertEqual(observed[0], b"\x05\x01\x00")
                if mode == "success":
                    self.assertEqual(result["state"], "ok")
                    self.assertEqual(observed[1], b"\x05\x01\x00\x03\x0agithub.com\x01\xbb")
                    self.assertEqual(observed[2], b"GET / HTTP/1.1\r\n")
                    tls.assert_awaited_once_with(probes.tls_context(), server_hostname="github.com")
                else:
                    self.assertEqual(result["state"], mode)


class JointTests(unittest.TestCase):
    def run_probe(self, site, endpoints, timeout=1):
        ports = []
        async def request(port, host, path, progress):
            self.assertIn(host, probes.PROBE_HOSTS)
            progress.on_port(32000 + len(ports))
            response = endpoints[host + path]
            if response is None:
                await asyncio.sleep(2)
            if isinstance(response, Exception):
                raise response
            return response
        with patch.object(probes, "_request", side_effect=request):
            result = probes.joint_probe(12345, site, timeout, threading.Event(), on_port=ports.append)
        self.assertEqual(len(ports), len(endpoints))
        self.assertNotIn("secret", str(result))
        self.assertNotIn("192.0.2.4", str(result))
        for check in result["checks"]:
            self.assertTrue({"state", "detail", "phase", "ms", "label", "code"} <= check.keys())
        return result

    def test_chatgpt(self):
        data = {
            "chatgpt.com/": (200, {}, "<title>ChatGPT</title>"),
            "chatgpt.com/cdn-cgi/trace": (200, {}, "h=chatgpt.com\nip=192.0.2.4\nloc=sg\n"),
            "api.openai.com/compliance/cookie_requirements": (200, {}, '{"require_cookie_consent":false}'),
        }
        result = self.run_probe("ChatGPT", data)
        self.assertEqual((result["state"], result["region"]), ("ok", "SG"))
        for response, expected in [
            ((403, {}, '{"error":{"code":"unsupported_country","message":"secret"}}'), "region"),
            ((401, {}, "{}"), "auth"), ((200, {}, "<title>ChatGPT</title>"), "unknown"),
            ((200, {}, '{"secret":1}'), "unknown"), (ConnectionResetError(), "reset"),
        ]:
            data["api.openai.com/compliance/cookie_requirements"] = response
            result = self.run_probe("ChatGPT", data)
            self.assertEqual(result["state"], "partial")
            self.assertEqual(result["checks"][2]["state"], expected)
        data["chatgpt.com/"] = (403, {"cf-mitigated": "challenge"}, "")
        self.assertEqual(self.run_probe("ChatGPT", data)["state"], "challenge")
        data["chatgpt.com/"] = ConnectionRefusedError()
        self.assertEqual(self.run_probe("ChatGPT", data)["state"], "refused")

    def test_gemini(self):
        data = {"gemini.google.com/": (200, {}, '<title>Gemini</title><meta name="geo.region" content="ZZ">'),
                "gemini.google.com/app": (302, {"location": "/?error=unsupported_region&token=secret"}, "")}
        result = self.run_probe("Gemini", data)
        self.assertEqual(result["checks"][1]["state"], "region")
        self.assertEqual(result["region"], "ZZ")
        data["gemini.google.com/"] = (200, {}, '<title>Gemini</title><script>[1,2,1,200,"AAA"]</script>')
        data["gemini.google.com/app"] = (200, {}, "<title>Gemini</title>")
        result = self.run_probe("Gemini", data)
        self.assertEqual((result["state"], result["region"]), ("ok", "AAA"))
        data["gemini.google.com/app"] = None
        result = self.run_probe("Gemini", data, timeout=0.12)
        self.assertEqual(result["state"], "partial")
        self.assertLess(result["ms"], 800)
        self.assertEqual(result["checks"][1]["state"], "timeout")

    def test_rendered(self):
        for text, url, state in [
            ("Gemini isn’t currently available in your country.", "", "region"),
            ("Gemini 在你所在的地区暂时不可用", "", "region"),
            ("Ask Gemini Sign in", "", "ok"), ("Sign in to use Gemini", "", "auth"),
            ("Gemini", "https://www.google.com/sorry/index?secret", "challenge"),
            ("", "https://accounts.google.com/ServiceLogin?secret", "auth"),
            ("", "https://gemini.google.com/unsupported-region", "region"),
            ("", "https://evil.invalid/unsupported-region", "unknown"),
            ("Gemini is unavailable", "", "blocked"),
        ]:
            actual, detail = probes.classify_rendered_gemini(text, url)
            self.assertEqual(actual, state)
            self.assertNotIn("secret", detail)

    def test_github_cancel(self):
        result = self.run_probe("GitHub", {"github.com/": (200, {}, "<title>GitHub</title>")})
        self.assertEqual(result["state"], "ok")
        cancel = threading.Event()
        cancel.set()
        with patch.object(probes, "_request") as request:
            self.assertEqual(probes.joint_probe(12345, "ChatGPT", 1, cancel)["state"], "cancelled")
            request.assert_not_called()


if __name__ == "__main__":
    unittest.main()
