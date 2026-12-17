import io
from pathlib import Path
import subprocess
import sys
import threading
import time
import unittest
from unittest.mock import patch, Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import rendercheck as rc


class RenderTests(unittest.TestCase):
    def setUp(self):
        self.cancel = threading.Event()

    def test_visible(self):
        source = """<html><head><title>Gemini isn't supported in your country</title></head>
            <body><script>unsupported_region</script><style>unsupported_region</style>
            <template>unsupported_region</template><span aria-hidden="true">unsupported_region</span>
            <div hidden><b>unsupported_region</b></div>
            <div style="display: none !important;">unsupported_region</div>
            <div style="visibility: hidden">unsupported_region</div>
            <p>Ask Gemini</p><button>Sign in</button></body></html>"""
        self.assertEqual(rc._interpret(source.encode())[0], "ok")
        for text, expected in (("Gemini isn't currently supported in your country", "region"),
                               ("Please verify you are human", "challenge"),
                               ("Sign in to continue", "auth"), ("ERR_PROXY_CONNECTION_FAILED", "unknown"),
                               ("", "unknown")):
            self.assertEqual(rc._interpret(f"<body>{text}</body>".encode())[0], expected)

    def test_profile(self):
        paths = []
        def fake(args, deadline, cancel):
            self.assertIn("--proxy-server=socks5://127.0.0.1:45555", args)
            self.assertIn("--proxy-bypass-list=<-loopback>", args)
            self.assertIn("--incognito", args)
            self.assertIn("--dump-dom", args)
            self.assertEqual(args[-1], "https://gemini.google.com/app")
            path = Path(next(i.split("=", 1)[1] for i in args if i.startswith("--user-data-dir=")))
            self.assertTrue(path.is_dir())
            paths.append(path)
            return b"<body>Ask Gemini secret 192.0.2.1</body>", ""
        with patch.object(rc, "_browser", return_value="mock"), patch.object(rc, "_capture", side_effect=fake):
            for _ in range(2):
                result = rc.rendered_gemini(45555, 15, self.cancel)
                self.assertEqual(result["state"], "ok")
                self.assertIsNone(result["code"])
                self.assertNotIn("secret", str(result))
                self.assertNotIn("192.0.2.1", str(result))
                self.assertFalse(paths[-1].exists())
        self.assertNotEqual(paths[0], paths[1])

    def test_no_launch(self):
        with patch.object(rc, "_browser", return_value=None), patch.object(rc.subprocess, "Popen") as launch:
            for port in (0, 12345, 65536):
                self.assertEqual(rc.rendered_gemini(port, 20, self.cancel)["state"], "unknown")
            self.cancel.set()
            self.assertEqual(rc.rendered_gemini(12345, 20, self.cancel)["state"], "unknown")
            launch.assert_not_called()

    def test_process_cleanup(self):
        for mode in ("success", "failure", "timeout", "cancel"):
            self.cancel.clear()
            proc = Mock(pid=8192, stdout=io.BytesIO(b"<body>Ask Gemini</body>"))
            def wait(timeout):
                if timeout == 1 or mode == "success":
                    return 0
                if mode == "failure":
                    return 1
                if mode == "cancel":
                    self.cancel.set()
                time.sleep(min(timeout, 0.005))
                raise subprocess.TimeoutExpired("mock", timeout)
            proc.wait.side_effect = wait
            proc.poll.return_value = None
            with patch.object(rc, "_WINDOWS", False), patch.object(rc.os, "killpg", create=True) as kill, \
                    patch.object(rc.signal, "SIGKILL", 9, create=True), \
                    patch.object(rc.subprocess, "Popen", return_value=proc) as launch:
                data, msg = rc._capture(["mock"], time.monotonic() + 0.2, self.cancel)
                self.assertEqual(data is not None, mode == "success")
                self.assertEqual(bool(msg), mode != "success")
                self.assertTrue(launch.call_args.kwargs["start_new_session"])
                kill.assert_called_once_with(8192, 9)
                self.assertTrue(proc.stdout.closed)

    def test_windows_job(self):
        proc = Mock(stdout=io.BytesIO(b"ok"))
        proc.wait.return_value = 0
        release = Mock()
        with patch.object(rc, "_WINDOWS", True), patch.object(rc.subprocess, "CREATE_NO_WINDOW", 0x08000000, create=True), \
                patch.object(rc, "_attach_windows", return_value=release) as attach, \
                patch.object(rc.subprocess, "Popen", return_value=proc) as launch:
            data, _ = rc._capture(["mock"], time.monotonic() + 1, self.cancel)
            self.assertEqual(data, b"ok")
            self.assertTrue(launch.call_args.kwargs["creationflags"] & 4)
            attach.assert_called_once_with(proc)
            release.assert_called_once()

    def test_failure(self):
        with patch.object(rc, "_browser", return_value="mock"), patch.object(rc, "_capture", side_effect=OSError("secret")):
            result = rc.rendered_gemini(10000, 15, self.cancel)
            self.assertEqual(result["state"], "unknown")
            self.assertNotIn("secret", str(result))


if __name__ == "__main__":
    unittest.main()
