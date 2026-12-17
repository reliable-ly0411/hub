import csv
from dataclasses import replace
import json
from pathlib import Path
from queue import Queue
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from types import SimpleNamespace
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from profiles import Profile
from checks import plan, Run, SITES, timestamp
from diagnostics import Diagnostics, classify_line
from isolation import Guard, ProtectionError, direct_rule, safe_server, core_config, NodeError
from control import Cache, Controller, export_csv

p = Profile("1", "=bad", "+group", "Test", "1"*64, True, "", {"tag":"proxy","protocol":"blackhole"}, "example.org",443)
r = {"state":"ok", "ms":120, "code":200, "phase":"站点响应", "detail":"已通过", "at":timestamp()}


class TestDiagnostics(unittest.TestCase):
    def test_exact_flow(self):
        d=Diagnostics()
        for s in SITES:
            d.begin(s)
        d.register("GitHub", 49871)
        d.feed("[Info] [141] from tcp:127.0.0.1:49871 accepted")
        d.feed("[Info] [121] TCP Connect request to tcp:chatgpt.com:443")
        d.feed("[Info] [141] lookup private.example.com > no such host")
        d.feed("[Info] [121] connectex: actively refused")
        d.feed("[Info] [221] authentication failed or password")
        brief={"state":"reset", "code":None, "detail":"connection dropped"}
        self.assertEqual(d.enrich("ChatGPT", brief)["state"], "refused")
        self.assertEqual(d.enrich("Gemini", brief), brief)
        self.assertEqual(d.enrich("GitHub", brief)["state"], "dns")
        self.assertNotIn("private", str(d.enrich("GitHub", brief)))
        self.assertEqual(d.enrich("GitHub", r),r)
        d.begin("GitHub")
        d.feed("[Warning] [141] x509: certificate is valid for test")
        self.assertEqual(d.enrich("GitHub", brief), brief)

    def test_error_order(self):
        for line,state in (("failed to dial to out > x509: expired","certificate"),
                           ("no recent network activity", "timeout"), ("websocket: bad handshake", "transport"),
                           ("lookup example.net: i/o timeout","dns"), ("connection reset by peer","reset")):
            self.assertEqual(classify_line(line)[1],state)


class TestGuard(unittest.TestCase):
    def test_tun(self):
        core=Path("C:/apps/bin/xray.exe")
        rule={"process_path":[str(core)], "outbound":"direct"}
        pre={"route":{"rules":[{"action":"hijack-dns","port":[53]},rule]},
             "outbounds":[{"type":"direct","tag":"direct"}]}
        self.assertTrue(direct_rule(pre,core))
        self.assertFalse(direct_rule(pre,Path("D:/other/xray.exe")))
        pre["route"]["rules"].insert(0,{"outbound":"proxy"})
        self.assertFalse(direct_rule(pre,core))
        pre["route"]["rules"]=[dict(rule, invert=True)]
        self.assertFalse(direct_rule(pre,core))

    def test_fail_closed(self):
        for host in ["127.0.0.1","::1","localhost","10.0.0.2","169.254.0.1"]:
            self.assertFalse(safe_server(host,443))
        with self.assertRaises(NodeError):core_config({"protocol":"freedom","tag":"proxy"},56781)
        conf=core_config(p.outbound,56781)
        self.assertEqual(conf['inbounds'][0]['listen'],'127.0.0.1')
        self.assertEqual(conf['outbounds'][0]['protocol'],'blackhole')
        self.assertNotIn('freedom',json.dumps(conf))
        self.assertEqual(conf['routing']['rules'][0]['port'],'443')
        g=Guard.__new__(Guard)
        g._state=('old',)
        g.state=lambda:('new',)
        with self.assertRaises(ProtectionError):g.verify()


class TestController(unittest.TestCase):
    def test_cache_and_export(self):
        with tempfile.TemporaryDirectory() as d:
            db=Cache(Path(d)/"data/results.sqlite3")
            db.save([(p.fingerprint,"GitHub",r), (p.fingerprint,"ChatGPT",dict(r,state="running"))])
            self.assertEqual(db.read([p])["1"]["GitHub"]["ms"],120)
            self.assertNotIn("ChatGPT",db.read([p])["1"])
            self.assertEqual(db.read([replace(p,fingerprint="2"*64)]),{})
            self.assertNotIn(b"=bad",db.path.read_bytes())
            dest=Path(d)/"test.csv"
            export_csv(dest,[p],db.read([p]),{"ok":"通过","":"未测"})
            with dest.open(encoding="utf-8-sig",newline="") as f:
                rows=list(csv.reader(f))
            self.assertEqual(len(rows[0]),len(rows[1]))
            self.assertEqual(rows[1][0],"'=bad")
            self.assertEqual(rows[1][1],"'+group")
            self.assertNotIn(p.server,dest.read_text(encoding="utf-8-sig"))

    def test_subset(self):
        pick=plan([p],["1"],SITES,{"1":{"GitHub":r,"Gemini":dict(r,state="challenge")}},True)
        self.assertEqual(pick,[(p,("Gemini",))])
        self.assertFalse(plan([p],["1"],["GitHub"],{"1":{"GitHub":r}},True))

    def test_cancel_restore(self):
        with tempfile.TemporaryDirectory() as d, patch("control.Controller.reload",return_value=""):
            c=Controller(d,install=d)
            c.profiles=[p]
            c._by_id={p.id:p}
            c.results={p.id:{"ChatGPT":dict(r)}}
            c._counts={"ok":0,"skipped":0}
            c._start=time.monotonic()
            c._run=SimpleNamespace(events=Queue(),cancel=threading.Event())
            c._run.events.put((p.id,"ChatGPT",dict(r,state="running")))
            c._run.events.put((p.id,"GitHub",dict(r)))
            c.poll()
            self.assertEqual(c.results[p.id]["ChatGPT"]["state"],"running")
            c.stop()
            c._run.events.put((None,None,""))
            c.poll()
            self.assertFalse(c.busy)
            self.assertEqual(c.results[p.id]["ChatGPT"],r)
            self.assertEqual(c.cache.read([p])[p.id]["GitHub"]["state"],"ok")

    def test_retry_and_cleanup(self):
        class FakeWorker:
            port=43211
            def __init__(self,*args): self.diagnostic=Diagnostics()
            def __enter__(self): return self
            def __exit__(self,*args): pass
            def is_owner(self): return True
        with patch("checks.Worker",FakeWorker),patch("checks.probe",side_effect=[dict(r,code=None,state="reset"),r]) as check:
            run=Run(SimpleNamespace(verify=lambda:None),[(p,("GitHub",))],1,4,True)
            run.thread.start()
            run.thread.join(4)
            self.assertFalse(run.thread.is_alive())
            self.assertEqual(check.call_count,2)
            self.assertEqual(run.failure,"")
            self.assertEqual(run.events.get()[2]["state"],"running")
            self.assertEqual(run.events.get()[2]["state"],"running")
            self.assertEqual(run.events.get()[2]["state"],"ok")
