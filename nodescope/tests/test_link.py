import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import link


class LinkTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.data = self.root / "local"
        self.enterContext(patch.dict(os.environ, V2RAYN_HOME="before", V2RAYN_BIN="elsewhere"))
        self.client = link.Link(self.data)
        self.running = self.enterContext(patch.object(link.isolation.host, "processes", return_value=[]))
        self.launch = self.enterContext(patch.object(link, "_launch"))
        self.check = self.enterContext(patch.object(link, "_check_install"))
        self.enterContext(patch.object(link, "tun_notice", return_value=""))
        self.enterContext(patch.object(link, "_protect", side_effect=lambda data,*args: data))
        self.pipe = self.enterContext(patch.object(link, "_windows_pipe" if link._WINDOWS else "_unix_pipe"))
        self.reply = dict(pid=22, ok=True, message="", previous="", active="first")
        self.pipe.return_value = b"\xef\xbb\xbf" + json.dumps(self.reply).encode() + b"\r\n"

    def wait(self):
        for _ in range(200):
            if not self.client._queue.empty():
                return self.client.poll(self.root)
            time.sleep(.01)
        self.fail("background task did not complete")

    def start(self):
        def launch(root, native, sid):
            self.assertEqual(root, self.root)
            self.assertRegex(sid, '^[0-9a-f]{32}$')
            self.running.return_value = [(22, 1, link._EXE.lower(), native)]
            return Mock(pid=22, poll=lambda: None)
        self.launch.side_effect = launch
        self.assertEqual(self.client.connect(self.root), "")
        self.assertTrue(self.client.switching)
        self.assertEqual(self.wait(), self.reply)
        self.assertTrue(self.client.linked)
        self.assertFalse(self.client.switching)

    def test_stock_no_mutation(self):
        self.running.return_value = [(99, 1, link._EXE.lower(), self.root / link._EXE)]
        self.client.poll(self.root)
        self.assertIsNone(self.wait())
        self.assertEqual(self.client.connect(self.root), "")
        self.assertFalse(self.wait()["ok"])
        self.assertFalse(self.data.exists())
        self.assertFalse(self.client.linked)
        self.launch.assert_not_called()
        self.pipe.assert_not_called()

    def test_start_switch_reconnect(self):
        self.start()
        self.assertEqual(os.environ["V2RAYN_HOME"], str(self.root))
        self.assertEqual(os.environ["V2RAYN_BIN"], str(self.client.native.parent))
        self.assertNotIn("NODESCOPE_LINK", os.environ)
        self.assertEqual(self.client.send(self.root, "balance", "first", ["1","2"], "random"), "")
        self.assertTrue(self.client.send(self.root, "activate", "first", ["1"]))
        self.assertTrue(self.wait()["ok"])
        self.assertEqual(json.loads(self.pipe.call_args.args[2]),
                         dict(op="balance",expected="first",ids=["1","2"],mode="random"))
        self.client.poll(self.root / "other")
        self.assertIsNone(self.wait())
        self.assertFalse(self.client.linked)
        self.assertEqual(os.environ["V2RAYN_HOME"], "before")
        self.assertEqual(os.environ["V2RAYN_BIN"], "elsewhere")
        self.client = link.Link(self.data)
        self.assertIsNone(self.client.poll(self.root))
        self.assertIsNone(self.wait())
        self.assertTrue(self.client.linked)
        self.launch.assert_called_once()
        self.running.return_value = []
        self.client._next = 0
        self.client.poll(self.root)
        self.assertIsNone(self.wait())
        self.assertFalse(self.client.linked)
        self.assertEqual(os.environ["V2RAYN_HOME"], "before")

    def test_pid_mismatch_no_retry(self):
        self.start()
        self.pipe.return_value = json.dumps(dict(self.reply,pid=23)).encode() + b"\n"
        self.assertEqual(self.client.send(self.root, "activate", "first", ["2"]), "")
        self.assertFalse(self.wait()["ok"])
        self.assertFalse(self.client.linked)
        self.assertEqual(self.pipe.call_count, 2)

    def test_version_gate_nonblocking(self):
        block = threading.Event()
        self.addCleanup(block.set)
        def delayed(*args):
            block.wait(2)
            raise link._Issue("wrong version")
        self.check.side_effect = delayed
        self.assertEqual(self.client.connect(self.root), "")
        self.assertIsNone(self.client.poll(self.root))
        block.set()
        self.assertFalse(self.wait()["ok"])
        self.launch.assert_not_called()

    def test_posix_metadata(self):
        exe = self.root / "v2rayN"
        exe.write_bytes(b"example")
        exe.chmod(0o755)
        with patch.object(link, "_WINDOWS", False):
            self.assertFalse(link._version_ok(exe, native=True))
            (self.root / "NodeScope.version").write_text("7.25.6\n")
            self.assertTrue(link._version_ok(exe, native=True))
            self.assertFalse(link._version_ok(exe))
            (self.root / "VERSION").write_text("7.25.7")
            self.assertFalse(link._version_ok(exe))
            (self.root / "VERSION").write_text("7.25.6")
            self.assertTrue(link._version_ok(exe))
