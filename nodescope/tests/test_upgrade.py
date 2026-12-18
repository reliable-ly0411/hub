from pathlib import Path
from unittest.mock import patch, Mock
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
import asyncio, json, sqlite3, tempfile, unittest, zlib
from dataclasses import replace
import probes, link
from profiles import Profile
from control import Controller, Cache


class ExtendedProbeTests(unittest.TestCase):
    def test_late_gemini_marker_and_cap(self):
        async def read(large):
            reader=asyncio.StreamReader()
            content=zlib.compress(b'a'*850000+b',2,1,200,"JPN"'+b'b'*2200000,wbits=31)
            reader.feed_data(content)
            reader.feed_eof()
            return await probes._body(reader,{'content-encoding':'gzip','content-length':str(len(content))},gemini_app=large)
        text=asyncio.run(read(True))
        self.assertEqual(len(text),2097152)
        self.assertIn('"jpn"',text)
        self.assertEqual(len(asyncio.run(read(False))),196608)

    def test_guarded_region(self):
        async def check(*args):
            return dict(state="ok",code=200,detail="test",phase="test",ms=10), region
        with patch("probes._check",check):
            for region, classification in (("CHN","risk"),("HKG","ok"),("JPN","ok"),("","partial")):
                result=probes.joint_probe(5000,"Gemini",5,Mock(is_set=lambda:False))
                self.assertEqual(result["state"],classification)

    def test_legacy_cache_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"cache"
            with sqlite3.connect(path) as db:
                db.execute("create table checks(fingerprint,site,state)")
                db.execute("insert into checks values('a','Gemini','ok')")
            db.close()
            p=Mock(fingerprint='a',id='1')
            cache=Cache(path)
            self.assertEqual(cache.read([p]),{})
            cache.save([("a","Gemini",dict(state="risk",region="CHN",checks=[{"state":"ok"}]))])
            value=cache.read([p])["1"]["Gemini"]
            self.assertEqual((value["region"],value["checks"][0]["state"]),("CHN","ok"))


class Commands(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        cfg=self.root/"guiConfigs"
        cfg.mkdir()
        (cfg/"guiNDB.db").touch()
        self.config=cfg/"guiNConfig.json"
        self.select("1")
        self.rows=[Profile(str(n),"name","group","VLESS",str(n)*64,True,"",{},"test.invalid",443)
                   for n in range(1,4)]
        self.enterContext(patch("control.read_profiles",side_effect=lambda path:self.rows[:]))
        self.controller=Controller(self.root/"own",self.root)
        self.client=Mock(linked=True,switching=False,status="connected")
        self.client.send.return_value=""
        self.client.poll.return_value=None
        self.controller.link=self.client

    def select(self,key):
        self.config.write_text(json.dumps({"IndexId":key}),encoding="utf-8")

    def test_confirm_undo(self):
        c=self.controller
        self.assertEqual(c.activate('2'),'')
        self.client.send.assert_called_once_with(self.root,"activate","1",["2"],"")
        self.select("2")
        self.client.poll.return_value=dict(ok=True,active='2',previous='1',message='ok')
        c.poll()
        self.assertTrue(c.can_undo)
        self.assertEqual(c.undo(),'')
        self.client.send.assert_called_with(self.root,"activate","2",["1"],"")
        self.select('1')
        self.client.poll.return_value=dict(ok=True,active='1',previous='2',message='ok')
        c.poll()
        self.assertFalse(c.can_undo)

    def test_busy_changed_missing_and_unknown(self):
        c=self.controller
        self.client.switching=True
        self.assertTrue(c.activate("2"))
        self.client.switching=False
        c._run=Mock()
        self.assertTrue(c.balance(["1","2"],"Random"))
        c._run=None
        self.assertTrue(c.balance(["2","2"],"RoundRobin"))
        self.assertTrue(c.balance(["2","3"],"other"))
        self.assertTrue(c.balance(["2","9"],"LeastPing"))
        self.rows[1]=replace(self.rows[1],fingerprint="modified")
        self.assertTrue(c.activate("2"))
        self.select("2")
        self.assertTrue(c.activate("3"))
        self.client.send.assert_not_called()

    def test_preserve_tun(self):
        self.config.write_text('{"TunModeItem":{"EnableTun":true}}')
        with patch("link._WINDOWS",False):
            self.assertIn("TUN",link.tun_notice(self.root))

    def test_preflight_balance(self):
        c=self.controller
        self.assertEqual(c.balance(["2","3"],"LeastPing"),"")
        self.client.send.assert_called_once_with(self.root,"balance","1",["2","3"],"LeastPing")
        self.rows.append(replace(self.rows[0],id="9",protocol="策略组",error="skip",fingerprint="p"))
        self.select("9")
        self.client.poll.return_value=dict(ok=True,active="9",previous="1",message="done")
        c.poll()
        self.assertTrue(c.can_undo)
        self.assertIn("9",c._by_id)
        self.assertTrue(c.balance(["2","9"],"Random"))
        self.assertEqual(self.client.send.call_count,1)
