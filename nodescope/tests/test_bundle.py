import sys
import plistlib
import tempfile
from pathlib import Path
import unittest
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]
from build_portable import bundle_client
from portable import Companion
from build_icons import generate, SOURCE
from build_posix import mac_bundle


class PackageTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = Path(folder.name)

    def test_companion_is_lazy_and_persistent(self):
        native = self.dir / "native"
        native.mkdir()
        (native / "v2rayN.exe").write_bytes(b"mock")
        (native / "NodeScope.version").write_bytes(b"7.25.6\n")
        (native / "private.json").write_bytes(b"private")
        bundle = self.dir / "client.zip"
        bundle_client(native, bundle)
        with ZipFile(bundle) as archive:
            self.assertNotIn("private.json", archive.namelist())
        client = Companion(bundle, self.dir / "data")
        self.assertFalse(client.exe.exists())
        client.prepare()
        self.assertEqual(client.exe.read_bytes(), b"mock")
        client.prepare()
        client.exe.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            client.prepare()
        self.assertEqual(client.exe.read_bytes(), b"changed")

    def test_mac_app(self):
        try:
            import PIL
        except ImportError:
            self.skipTest("Pillow only needed at build time")
        resources = mac_bundle(self.dir, "2.0.0-beta.3")
        info = plistlib.loads((resources.parent / "Info.plist").read_bytes())
        self.assertEqual(info["CFBundleVersion"], "2.0.0b3")
        self.assertTrue((resources / info["CFBundleIconFile"]).is_file())
        self.assertTrue((resources.parent / "MacOS" / info["CFBundleExecutable"]).is_file())

    @unittest.skipUnless(sys.platform == "win32", "Windows Tk icon handles")
    def test_tk_window_icons(self):
        import ctypes
        import tkinter as tk
        import nodescope

        try:
            generate(self.dir / "nodescope.ico")
        except ImportError:
            self.skipTest("Pillow only needed at build time")
        root = tk.Tk()
        self.addCleanup(root.destroy)
        root.withdraw()
        from unittest.mock import patch
        with patch.object(nodescope, "__file__", str(self.dir / "nodescope.py")):
            nodescope.set_icon(root, tk)
        root.update_idletasks()
        user = ctypes.windll.user32
        window = user.GetParent(root.winfo_id())
        # WM_GETICON 的 ICON_SMALL、ICON_BIG 应使用各自的图层。
        small, big = (user.SendMessageW(window, 0x7F, kind, 0) for kind in (0, 1))
        self.assertTrue(small and big)
        self.assertNotEqual(small, big)

    def test_generated_icons(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("Pillow only needed at build time")
        with Image.open(SOURCE) as original:
            for fmt in ("png", "ico", "icns"):
                with self.subTest(fmt=fmt), Image.open(generate(self.dir / f"icon.{fmt}")) as image:
                    self.assertEqual(image.format, fmt.upper())
                    if fmt == "icns":
                        image = image.icns.getimage((256, 256, 1))
                    self.assertEqual(image.convert("RGBA").tobytes(), original.convert("RGBA").tobytes())
