"""Scheduling tests use only in-memory workers and synthetic results."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
import threading
import time
from types import SimpleNamespace
from unittest.mock import patch, Mock
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import checks
import probes


def item(label, state="ok"):
    return dict(label=label, state=state, detail=label + state, phase="测试",
                code=200 if state == "ok" else None, ms=10)


def page(state="ok", app="ok"):
    return dict(state=state, phase="联合预检", detail="原判断", ms=15,
                code=200 if state in ("partial", "ok") else None,
                checks=[item("首页", "ok" if state == "partial" else state), item("应用入口", app)],
                evidence="原始证据")


class ChecksTests(unittest.TestCase):
    def setUp(self):
        self.node = SimpleNamespace(id=77, outbound={"tag": "proxy"})
        self.runjob = checks.Run(Mock(), [(self.node, ("Gemini",))], 1, 5, False, render_gemini=True)
        self.worker = Mock(port=33001)
        self.worker.is_owner.return_value = True

    def last(self):
        return self.runjob.events.queue[-1][2]

    def test_joint(self):
        self.assertIs(checks.probe, probes.joint_probe)
        self.assertIn("partial", checks.FAILED)
        self.assertEqual(checks.plan([self.node], [77], ["Gemini"], {77: {"Gemini": page("partial")}},
                                     True), [(self.node, ("Gemini",))])

    def test_region_priority(self):
        with patch("checks.Worker") as w, patch("checks.probe", return_value=page("partial", "region")):
            self.runjob._page(self.node, self.worker, "Gemini", 0)
            self.assertEqual(self.last()["state"], "region")
            self.assertIn("应用入口", self.last()["detail"])
            w.assert_not_called()

    def test_auxiliary_not_primary(self):
        self.worker.diagnostic.enrich.return_value = dict(state="dns", detail="节点解析失败")
        with patch("checks.Worker") as w, patch("checks.probe", return_value=page("timeout", "ok")):
            self.runjob._page(self.node, self.worker, "ChatGPT", 0)
            self.assertEqual(self.last()["state"], "timeout")
            self.assertEqual(self.last()["detail"], "原判断")
            self.assertIn("未定位", self.last()["evidence"])
            w.assert_not_called()

    def test_render_verdict(self):
        for state, expected in (("auth", "auth"), ("unknown", "partial"), ("region", "region"),
                                ("challenge", "challenge"), ("ok", "ok")):
            with patch("checks.Worker") as w, patch("checks.probe", return_value=page()), \
                    patch("checks.rendered_gemini", return_value=item("匿名渲染", state)) as render:
                w.return_value.__enter__.return_value.port = 53001
                self.runjob._page(self.node, self.worker, "Gemini", 0)
                self.assertTrue(w.call_args.kwargs["browser"])
                render.assert_called_once_with(53001, 12, self.runjob.cancel)
                self.assertEqual(self.last()["state"], expected)
                self.assertEqual(len(self.last()["checks"]), 3)
                self.assertIn("匿名渲染", self.last()["evidence"])

    def test_slots(self):
        count = peak = 0
        lock = threading.Lock()
        def fake(*args):
            nonlocal count, peak
            with lock:
                count += 1
                peak = max(peak, count)
            time.sleep(.04)
            with lock:
                count -= 1
            return item("匿名渲染")
        with patch("checks.Worker"), patch("checks.rendered_gemini", side_effect=fake), \
                ThreadPoolExecutor(max_workers=3) as pool:
            futures = [pool.submit(self.runjob._render, self.node, page()) for _ in range(3)]
            for f in futures:
                f.result(timeout=2)
        self.assertEqual(peak, 1)

    def test_disabled(self):
        self.runjob.render_gemini = False
        with patch("checks.Worker") as w, patch("checks.probe", return_value=page()):
            self.runjob._page(self.node, self.worker, "Gemini", 0)
            w.assert_not_called()
            self.assertEqual(len(self.last()["checks"]), 2)


if __name__ == "__main__":
    unittest.main()
