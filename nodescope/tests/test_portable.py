import io
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch, Mock
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import isolation as iso
import posixhost
import probes


class PortableTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        for entry in ("guiConfigs/guiNDB.db", "bin/xray/xray", "bin/xray/xray.exe",
                      "guiConfigs/guiNConfig.json", "binConfigs/config.json"):
            file = self.home / entry
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text('{}', encoding='utf8')
        (self.home / 'binConfigs/config.json').write_text('{"inbounds":[{"port":1080}]}')
        self.host = Mock()
        self.host.processes.return_value = [(21, 1, 'v2rayn', self.home / 'v2rayN'),
                                            (22, 21, 'xray', self.home / 'bin/xray/xray')]
        self.host.listeners.return_value = {('127.0.0.1', 1080, 22)}
        self.host.adapters.return_value = {}
        self.enterContext(patch.object(iso, "host", self.host))
        self.enterContext(patch.object(iso, "WINDOWS", False))
        self.enterContext(patch.dict(os.environ, {"V2RAYN_HOME": "", "V2RAYN_BIN": ""}))

    def test_linux(self):
        self.assertEqual(iso.find_install(), self.home)
        guard = iso.Guard(self.home)
        guard.verify()
        self.assertEqual(guard.ports, {1080})
        self.host.listeners.assert_called_with(True, pids={22})
        self.host.listeners.return_value = {('127.0.0.1', 1080, 999)}
        with self.assertRaises(iso.ProtectionError):
            guard.verify()

    def linux_interfaces(self):
        # 只替换系统接口枚举和 sysfs，保留实际的分类和 Guard 复查路径。
        net = self.home / "net"
        self.enterContext(patch.object(posixhost.sys, "platform", "linux"))
        self.enterContext(patch.object(posixhost, "Path", return_value=net))
        self.enterContext(patch.object(posixhost.socket, "if_nametoindex", return_value=8))
        stats = {}
        self.enterContext(patch.object(posixhost, "_ps")).return_value.net_if_stats.return_value = stats
        self.host.adapters.side_effect = posixhost.adapters

        def add(name, flags, kind=1, *, bridge=False, state="up,broadcast,running,multicast"):
            base = net / name
            base.mkdir(parents=True)
            (base / "type").write_text(str(kind))
            if flags is not None:
                (base / "tun_flags").write_text(flags)
            if bridge:
                (base / "master/bridge").mkdir(parents=True)
            stats[name] = SimpleNamespace(isup=True, flags=state)
        return add

    def test_linux_bridged_tap_and_live_tun(self):
        add = self.linux_interfaces()
        add("vnet0", "0x5002", bridge=True)
        add("tap0", "0x0002", bridge=True)
        self.assertEqual(posixhost.adapters(), {})
        guard = iso.Guard(self.home)
        guard.verify()
        add("custom0", "0x1001", 65534)
        self.assertEqual(set(posixhost.adapters()), {"custom0"})
        with self.assertRaisesRegex(iso.ProtectionError, "关闭 TUN"):
            guard.verify()

    def test_linux_ambiguous_taps_still_block(self):
        add = self.linux_interfaces()
        add("vnet0", "0x5002")  # 未接入网桥
        add("vnet1", "0x5001", bridge=True)
        add("vnet2", "0x5003", bridge=True)
        add("vnet3", "unknown", bridge=True)
        add("vnet4", "0x5002", 65534, bridge=True)
        add("vnet5", "0x5002", bridge=True, state="up,pointopoint")
        add("vpn0", "0x5002", bridge=True)
        add("tap0", None, bridge=True)
        add("custom0", None, 768)
        self.assertEqual(set(posixhost.adapters()), {
            "vnet0", "vnet1", "vnet2", "vnet3", "vnet4", "vnet5", "vpn0", "tap0", "custom0"})
        with self.assertRaisesRegex(iso.ProtectionError, "关闭 TUN"):
            iso.Guard(self.home)

    def test_linux_tun_config_still_blocks_with_only_bridged_tap(self):
        add = self.linux_interfaces()
        add("vnet0", "0x5002", bridge=True)
        (self.home / "guiConfigs/guiNConfig.json").write_text('{"TunModeItem":{"EnableTun":true}}')
        with self.assertRaisesRegex(iso.ProtectionError, "关闭 TUN"):
            iso.Guard(self.home)

    def test_mac(self):
        app = self.home / 'Applications/v2rayN.app'
        os.environ.update(V2RAYN_BIN=str(app), V2RAYN_HOME=str(self.home))
        self.host.processes.return_value[0] = (21, 1, "v2rayn", app / "Contents/MacOS/v2rayN")
        self.assertEqual(iso.find_install(), self.home)
        guard = iso.Guard(self.home)
        self.host.adapters.return_value = {"utun1": (9, None, "sing-tun/unknown")}
        with self.assertRaises(iso.ProtectionError):
            guard.verify()
        self.host.adapters.return_value = {}
        (self.home / "guiConfigs/guiNConfig.json").write_text('{"TunModeItem":{"EnableTun":true}}')
        with self.assertRaises(iso.ProtectionError):
            iso.Guard(self.home)

    def test_win(self):
        with patch.object(iso, "WINDOWS", True):
            for name in ("v2rayN.exe", "v2rayN.NodeScope.exe"):
                self.host.processes.return_value = [(21,1,name.lower(),self.home/name),
                                                    (22,21,"xray.exe",self.home/"bin/xray/xray.exe")]
                guard = iso.Guard(iso.find_install())
                guard.verify()
                self.assertEqual(guard.core.name, "xray.exe")

    def test_mac_routes(self):
        data = "Destination Gateway Flags Netif Expire\nfe80::%utun0 link#5 UCI utun0\ndefault link#6 UCS utun1\n"
        with patch.object(posixhost.subprocess, "check_output", return_value=data):
            self.assertEqual(posixhost._mac_routes(), {"utun1"})
        with patch.object(posixhost.subprocess, "check_output", return_value=""):
            with self.assertRaises(OSError):
                posixhost._mac_routes()

    def test_browser_config_and_close(self):
        out = {"tag": "proxy", "protocol": "blackhole"}
        for browser in [True, False]:
            conf = iso.core_config(out, 56789, browser=browser)
            domains = conf["routing"]["rules"][0]["domain"]
            self.assertEqual(conf["outbounds"][0]["tag"], "deny")
            self.assertNotIn("full:accounts.google.com", domains)
            if browser:
                self.assertIn("full:gemini.google.com", domains)
                self.assertIn("full:www.gstatic.com", domains)
                self.assertNotIn("full:chatgpt.com", domains)
            else:
                self.assertEqual(domains, ["full:" + h for h in probes.PROBE_HOSTS])
        proc = self.host.Supervised.return_value
        proc.stdin = io.BytesIO()
        proc.stdout = io.BytesIO()
        proc.poll.return_value = None
        proc.pid = 101
        guard = iso.Guard(self.home)
        self.host.listeners.return_value.add(("127.0.0.1", 56789, 101))
        with patch.object(iso.socket, "socket") as fake:
            fake.return_value.__enter__.return_value.getsockname.return_value = ("127.0.0.1", 56789)
            with iso.Worker(guard, out, threading.Event(), browser=True) as worker:
                self.assertTrue(worker.is_owner())
            proc.kill.assert_called_once()
            proc.wait.assert_called_once()
            self.assertTrue(proc.stdout.closed)

    def test_supervisor_parent_lost(self):
        with (patch.object(posixhost.subprocess, "Popen") as launch,
              patch.object(posixhost.os, "write"), patch.object(posixhost.os, "close"),
              patch.object(posixhost.os, "fstat", return_value=SimpleNamespace(st_mode=0o010000)),
              patch("signal.signal"), patch.object(posixhost.select, "select", return_value=([7], [], []))):
            child = launch.return_value
            child.poll.return_value = None
            child.pid = 400
            posixhost.supervise(["7", "8", str(self.home / "bin/xray/xray")])
            child.kill.assert_called_once()
            child.wait.assert_called_once()
