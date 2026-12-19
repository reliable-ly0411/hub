import importlib.util
import os
from pathlib import Path
import subprocess as sp
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]


def module(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / (name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


app = module("connect-phone")
installer = module("install-desktop")
phone = app.Phone("7-2.3", Path("/dev/bus/usb/007/004"), "test-device", True)


class TestConnection(unittest.TestCase):
    def test_dynamic_usb(self):
        with TemporaryDirectory() as d, patch.object(app, "SYS_USB", Path(d)):
            with self.assertRaisesRegex(app.ConnectionProblem, "没有找到"):
                app.find_phone()
            port = Path(d) / phone.port
            port.mkdir()
            for k, v in {"product": app.MODEL, "busnum": "7", "devnum": "4",
                         "serial": phone.serial}.items():
                (port / k).write_text(v)
            self.assertFalse(app.find_phone().debugging)
            interface = port / "7-2.3:1.1"
            interface.mkdir()
            for key, number in zip(["Class", "SubClass", "Protocol"], ["ff", "42", "01"]):
                (interface / ("bInterface" + key)).write_text(number)
            self.assertEqual(app.find_phone(), phone)
            (port / "devnum").write_text("18")
            self.assertEqual(app.find_phone().node.name, "018")
            (Path(d) / "1-1").symlink_to(port)
            with self.assertRaisesRegex(app.ConnectionProblem, "多台"):
                app.find_phone()

    def test_wrong_transport(self):
        listing = "other device usb:7-2.3\ntest-device device usb:1-2\nlocal:5555 device"
        self.assertEqual(app.device_state(listing, phone), "missing")

    def test_states(self):
        for status in ("device", "unauthorized", "offline", "no permissions"):
            listing = f"test-device  {status}  usb:7-2.3 model:any transport_id:2"
            expected = "denied" if status == "no permissions" else status
            self.assertEqual(app.device_state(listing, phone), expected)

    def test_denied_uses_own_server(self):
        with patch.object(app, "wait_state", side_effect=["denied", "device"]), \
                patch.object(app, "adb") as adb, patch.object(sp, "run") as run:
            with app.connection({}, phone) as (env, state):
                self.assertEqual(state, "device")
                self.assertTrue(env["ADB_SERVER_SOCKET"].startswith("localfilesystem:"))
                adb.assert_called_once_with(env, "--one-device", phone.serial, "start-server")
            run.assert_called_once_with([app.ADB, "kill-server"], env=env, capture_output=True, timeout=5)

    def test_existing_server_kept(self):
        with patch.object(app, "wait_state", return_value="device"), patch.object(sp, "run") as run:
            with app.connection({}, phone) as (env, state):
                self.assertEqual((env, state), ({}, "device"))
            run.assert_not_called()

    def test_unauthorized(self):
        with patch.object(app, "find_phone", return_value=phone), patch.object(app, "ensure_access"), \
                patch.object(app, "wait_state", return_value="unauthorized"), patch.object(app, "mirror") as start:
            self.assertIn("允许", app.connect("normal"))
            start.assert_not_called()

    def test_reuse(self):
        for kind in ("scrcpy", "scrcpy-ime"):
            out = f"0x01 0 234 {kind}.{kind} host " + app.TITLES["normal"]
            with patch.object(sp, "run", return_value=Mock(stdout=out, returncode=0)) as run:
                self.assertTrue(app.focus_existing())
                self.assertEqual(run.call_args.args[0], ["wmctrl", "-ia", "0x01"])

    def test_keyboard_modes(self):
        for mode in ("normal", "hid", "otg"):
            with patch.object(sp, "run", return_value=Mock(returncode=0, stdout=b"", stderr=b"")) as run:
                app.mirror({"ADB_SERVER_SOCKET": "localfilesystem:test"}, phone, mode)
                args = run.call_args.args[0]
                env = run.call_args.kwargs["env"]
                self.assertEqual(env["ADB_SERVER_SOCKET"], "localfilesystem:test")
                self.assertEqual("--prefer-text" in args, mode == "normal")
                self.assertEqual("--keyboard=uhid" in args, mode == "hid")
                self.assertEqual("--otg" in args, mode == "otg")
                self.assertEqual("--no-clipboard-autosync" in args, mode != "otg")
                self.assertEqual(args[0], app.IME_CLIENT if mode == "normal" else app.SCRCPY)
                if mode == "normal":
                    self.assertEqual(env["XMODIFIERS"], "@im=ibus")
                    self.assertEqual(env["SCRCPY_SERVER_PATH"], str(app.TOOLS / "scrcpy-server"))

    def test_injection_denied_fallback(self):
        responses = [Mock(returncode=1), Mock(returncode=0)]
        with patch.object(sp, "run", side_effect=responses) as run:
            app.mirror({}, phone, "normal")
            self.assertIn("--mouse=uhid", run.call_args.args[0])

    def test_disconnect(self):
        with patch.object(sp, "run", return_value=Mock(returncode=2)):
            with self.assertRaisesRegex(app.ConnectionProblem, "断开"):
                app.mirror({}, phone, "hid")


class TestInstaller(unittest.TestCase):
    def test_version(self):
        self.assertEqual((ROOT / "VERSION").read_text().strip(), installer.META["version"])

    def test_reject_bad_archive(self):
        with TemporaryDirectory() as d, patch.object(installer, "TOOLS", Path(d) / "tools" / installer.NAME):
            bad = Path(d) / "bad.tar.gz"
            bad.write_bytes(b"test")
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                installer.prepare(bad)
            self.assertFalse(installer.TOOLS.exists())

    def test_preserve_shortcut(self):
        with TemporaryDirectory() as d:
            shortcut = Path(d) / "连接手机.desktop"
            shortcut.write_text("existing")
            with self.assertRaisesRegex(ValueError, "同名"):
                installer.install_shortcut(Path(d))
            self.assertEqual(shortcut.read_text(), "existing")

    def test_desktop_entry(self):
        with TemporaryDirectory(prefix="中文 路径 ") as d:
            path = Path(d) / "test.desktop"
            text = installer.desktop_entry(Path(d))
            path.write_text(text)
            self.assertEqual(text.count(f'"{d}/connect-phone.py"'), 3)
            sp.run(["desktop-file-validate", path], check=True)

    def test_newline_in_path(self):
        with self.assertRaises(ValueError):
            installer.desktop_entry(Path("/tmp/test\nExec=example"))


if __name__ == "__main__":
    unittest.main()
