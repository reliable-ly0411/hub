"""检查不依赖可用网络、真实代理或已有配对记录的启动路径。"""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SRC = Path(__file__).resolve().parents[1] / "src"
sys.path.insert(0, str(SRC))
from control import Controller
import nodescope


class StartupTests(unittest.TestCase):
    def test_mac_resources_are_separate_from_data(self):
        entry = Path.home() / "NodeScope.app/Contents/Resources/nodescope.py"
        with patch.object(nodescope, "__file__", str(entry)), patch.object(sys, "platform", "darwin"):
            data, native = nodescope.app_dirs()
        self.assertEqual(data, Path.home() / "Library/Application Support/NodeScope/data")
        self.assertEqual(native, entry.resolve().parent / "native")

    def test_import_without_tls(self):
        code = """import ssl
def unavailable():
    raise ssl.SSLError("TLS init failed")
ssl.create_default_context = unavailable
import control, desktop
"""
        subprocess.run([sys.executable, "-B", "-c", code], cwd=SRC, check=True)

    def test_no_lookup_for_startup_check(self):
        with tempfile.TemporaryDirectory() as d, patch("control.find_install") as lookup:
            store = Controller(d, autoload=False)
            self.assertFalse(store.profiles)
            lookup.assert_not_called()
            self.assertFalse(list(Path(d).iterdir()))
            lookup.return_value = Path(d)
            store.load_initial()
            lookup.assert_called_once()

    def test_report_has_codes_no_user_paths(self):
        try:
            raise FileNotFoundError(2, "secret", "private.example")
        except OSError as error:
            report = nodescope.diagnostic("test", error)
        self.assertEqual(report["errno"], 2)
        self.assertIn("test_startup.py", str(report))
        for private in ("secret", "private.example", os.fspath(SRC.parent)):
            self.assertNotIn(private, str(report))
