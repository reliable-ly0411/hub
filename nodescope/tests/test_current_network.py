import asyncio
import json
from pathlib import Path
import tempfile
import ssl
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from current_network import configured_proxy, current_network, NetworkCheckError, summary


class NetworkTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.path = Path(self.dir.name)
        (self.path / "guiConfigs").mkdir()
        (self.path / "binConfigs").mkdir()

    def configuration(self, gui_ports, core):
        (self.path / "guiConfigs/guiNConfig.json").write_text(json.dumps({
            "Inbound": [{"LocalPort": p, "Protocol": pro} for p, pro in gui_ports],
            "TunModeItem": {"EnableTun": True},
        }))
        (self.path / "binConfigs/config.json").write_text(json.dumps({"inbounds": [
            {"port": p, "protocol": pro, "listen": addr} for p, pro, addr in core]}))

    def test_accept_confirmed_mixed_wildcard_as_loopback(self):
        self.configuration([(10808, "socks")], [(10808, "mixed", "0.0.0.0")])
        self.assertEqual(configured_proxy(self.path), (10808, "mixed"))

    def test_reject_unsupported_or_remote_listener(self):
        for addr in ("10.2.2.3", "127.0.0.2", None):
            with self.subTest(addr=addr):
                self.configuration([(10808, "socks")], [(10808, "mixed", addr)])
                with self.assertRaises(NetworkCheckError):
                    configured_proxy(self.path)
        self.configuration([(10808, "socks")], [(10808, "tun", "127.0.0.1")])
        with self.assertRaises(NetworkCheckError):
            configured_proxy(self.path)

    def test_reject_ambiguous_or_mismatched_port(self):
        self.configuration([(10808, "socks"), (10809, "http")], [
            (10808, "mixed", "0.0.0.0"), (10809, "http", "127.0.0.1")])
        with self.assertRaises(NetworkCheckError):
            configured_proxy(self.path)
        self.configuration([(10808, "socks")], [(10809, "mixed", "127.0.0.1")])
        with self.assertRaises(NetworkCheckError):
            configured_proxy(self.path)

    def test_tls_diagnostics(self):
        from probes import TLSSetupError
        self.configuration([(10808, "socks")], [(10808, "mixed", "127.0.0.1")])
        with patch("current_network.tls_context", side_effect=TLSSetupError("本机 TLS 初始化失败")), \
                patch("current_network._head") as head:
            with self.assertRaisesRegex(NetworkCheckError, "本机 TLS"):
                current_network(self.path, ["Gemini"])
            head.assert_not_called()
        exc = ssl.SSLCertVerificationError("private.example")
        exc.verify_code = 20
        with patch("current_network._head", side_effect=exc):
            message = summary(current_network(self.path, ["Gemini"]))
            self.assertIn("verify_code=20", message)
            self.assertNotIn("private", message)

    def test_use_only_fixed_hosts_and_distinguish_web_rejection(self):
        self.configuration([(10808, "socks")], [(10808, "mixed", "0.0.0.0")])
        async def fake_head(port, proto, target, _):
            self.assertEqual((port, proto), (10808, "mixed"))
            if target == "gemini.google.com":
                raise TimeoutError
            self.assertEqual(target, "chatgpt.com")
            return 403
        with patch("current_network._head", side_effect=fake_head) as stub:
            result = current_network(self.path, ["Gemini", "ChatGPT", "Gemini"])
            self.assertEqual(stub.call_count, 2)
            self.assertIn("未放行", summary(result))
            self.assertIn("请求超时", summary(result))
            self.assertIn("不代表任一候选节点", summary(result))
            with self.assertRaises(NetworkCheckError):
                current_network(self.path, ["unknown.invalid"])
            self.assertEqual(stub.call_count, 2)


if __name__ == "__main__":
    unittest.main()
