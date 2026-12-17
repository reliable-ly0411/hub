import json
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from profiles import read_profiles


class ProfilesTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        folder = self.root / 'guiConfigs'
        folder.mkdir()
        self.path = folder / 'guiNDB.db'
        with closing(sqlite3.connect(self.path)) as db:
            db.executescript("""
            CREATE TABLE SubItem(Id, Remarks, Enabled, PrevProfile, NextProfile, PreSocksPort, Sort);
            INSERT INTO SubItem VALUES('g','private-group',0,NULL,NULL,0,1);
            CREATE TABLE ProfileItem(IndexId, Subid, Remarks, ConfigType, ConfigVersion, Address,
              Port, Password, Network, StreamSecurity, ProtoExtra, TransportExtra, CertSha, AllowInsecure);
            """)
            for kind, proto, transport, net, sec in [
                (1, {'AlterId':'0'}, {'Path':'/demo'}, 'ws', ''),
                (3, {'SsMethod':'aes-256-gcm'}, {'RawHeaderType':'http','Host':'example.com'}, 'raw', ''),
                (5, {'Flow':'xtls-rprx-vision'}, {}, 'raw', 'tls'),
                (6, {}, {}, 'ws', 'tls'),
                (7, {'Ports':'4000:5000'}, {}, '', 'tls'),
                (5, {}, {}, 'ws', ''),
                (9, {}, {}, '', ''),
            ]:
                db.execute("INSERT INTO ProfileItem VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                           (str(db.total_changes), 'g', 'private-name', kind, 4, 'private.invalid',
                            443, 'private-password', net, sec, json.dumps(proto), json.dumps(transport),
                            'a'*64 if kind == 7 else '', 'true'))
            db.commit()

    def update(self, sql):
        with closing(sqlite3.connect(self.path)) as db:
            db.execute(sql)
            db.commit()

    def test_conversion(self):
        before = self.path.read_bytes()
        rows = read_profiles(self.root)
        self.assertEqual(before, self.path.read_bytes())
        self.assertEqual(len(rows), 7)
        self.assertNotIn('private', repr(rows))
        self.assertTrue(all(not p.group_enabled for p in rows))
        self.assertEqual([p.outbound['protocol'] for p in rows[:5]],
                         ['vmess', 'shadowsocks', 'vless', 'trojan', 'hysteria'])
        self.assertTrue(all(p.outbound['tag'] == 'proxy' for p in rows[:5]))
        streams = [p.outbound['streamSettings'] for p in rows[:5]]
        self.assertEqual(streams[0]['wsSettings']['path'], '/demo')
        self.assertEqual(streams[1]['rawSettings']['header']['request']['headers']['Host'], ['example.com'])
        self.assertEqual(rows[2].outbound['settings']['flow'], 'xtls-rprx-vision')
        self.assertNotIn('allowInsecure', streams[3]['tlsSettings'])
        self.assertEqual(streams[4]['tlsSettings']['pinnedPeerCertSha256'], 'a'*64)
        self.assertEqual(streams[4]['finalmask']['quicParams']['udpHop']['ports'], '4000-5000')
        self.assertTrue(all(p.error and p.outbound is None for p in rows[5:]))

    def test_delay_does_not_invalidate_cache(self):
        old = read_profiles(self.root)
        self.assertTrue(all(p.delay is None for p in old))
        self.update("CREATE TABLE ProfileExItem(IndexId, Delay, Speed, Sort)")
        self.update("INSERT INTO ProfileExItem VALUES ('3', 0, 25, 1), ('2', -1, 0, 2), ('1', 91, 100, 3)")
        new = read_profiles(self.root)
        self.assertEqual([p.delay for p in new], [91, -1, None, None, None, None, None])
        self.update("UPDATE ProfileExItem SET Delay=42, Speed=5, Sort=4-Sort")
        self.update("UPDATE SubItem SET Sort=99")
        changed = read_profiles(self.root)
        self.assertEqual([p.delay for p in changed[:3]], [42, 42, 42])
        for rows in (new, changed):
            self.assertEqual([p.fingerprint for p in rows], [p.fingerprint for p in old])

    def test_fingerprint_and_failure_isolation(self):
        old = read_profiles(self.root)
        self.update("UPDATE ProfileItem SET Password='changed' WHERE ConfigType=1")
        new = read_profiles(self.root)
        self.assertNotEqual(old[0].fingerprint, new[0].fingerprint)
        self.assertEqual(old[1].fingerprint, new[1].fingerprint)
        self.update("UPDATE ProfileItem SET ProtoExtra='private-invalid-json' WHERE ConfigType=1")
        broken = read_profiles(self.root)
        self.assertTrue(broken[0].error)
        self.assertNotIn('private', broken[0].error)
        self.assertIsNone(broken[0].outbound)
        self.assertEqual(broken[1], old[1])
        self.update("UPDATE SubItem SET NextProfile='chain'")
        self.assertTrue(all(p.outbound is None for p in read_profiles(self.root)))
