"""Hidden Tk controller tests. No client, browser or network is touched."""
import sys
import json
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path
from types import SimpleNamespace as NS

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
try:
    import tkinter as tk
    from desktop import Desktop, SITES
except ImportError:
    tk = None


@unittest.skipIf(tk is None, "Tk unavailable")
class DesktopTest(unittest.TestCase):
    def setUp(self):
        try:
            self.root = root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(str(exc))
        root.withdraw()
        self.addCleanup(root.destroy)
        self.calls = calls = []
        profiles = [NS(id=str(i), name=f"N{i}", group=str(i%3), group_enabled=False,
                       protocol="VLESS", delay=23, error="", server="example.invalid", port=443)
                    for i in range(120)]
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.data = Path(temp.name)
        self.c = NS(cache=NS(path=self.data / "results.sqlite3"), path="", profiles=profiles, results={}, version=3, status="", done=0,
                    total=0, busy=False, poll=lambda: None, linked=True, active_id="2",
                    link_status="connected", switching=False, can_undo=True,
                    render_gemini=False, activate=lambda k: calls.append(("active", k)),
                    balance=lambda ids, s: calls.append((s, *ids)), undo=lambda: calls.append("undo"))
        self.view = Desktop(root, self.c)
        root.update_idletasks()
        self.view.body.winfo_width = lambda: 1000
        self.view.body.winfo_height = lambda: 370
        self.view.draw()

    def tearDown(self):
        for task in self.root.tk.splitlist(self.root.tk.call("after", "info")):
            self.root.after_cancel(task)

    @patch("desktop.messagebox.askokcancel", side_effect=[False, True])
    def test_link_action(self, prompt):
        v = self.view
        self.c.connect = lambda: self.calls.append("connect")
        self.assertFalse(v.connect_btn.winfo_manager())
        self.c.linked = False
        self.c.link_status = "未连接" * 50
        v.refresh()
        self.root.update_idletasks()
        self.assertEqual(v.connect_btn.winfo_manager(), "pack")
        with_button = v.frames[0].winfo_reqwidth()
        self.assertLess(with_button, v.u(910))
        v.connect_btn.invoke()
        self.assertFalse(self.calls)
        v.connect_btn.invoke()
        self.assertEqual(self.calls, ["connect"])
        self.c.switching = True
        v.refresh()
        v.connect_btn.invoke()
        self.assertEqual(self.calls, ["connect"])
        self.c.switching = False
        v.refresh()
        v.connect_btn.invoke()
        self.assertEqual(prompt.call_count, 2)
        self.assertEqual(self.calls, ["connect", "connect"])
        self.c.linked = True
        v.refresh()
        self.root.update_idletasks()
        self.assertFalse(v.connect_btn.winfo_manager())
        self.assertLessEqual(v.frames[0].winfo_reqwidth(), with_button-v.connect_btn.winfo_reqwidth())

    def test_guarded_actions(self):
        v = self.view
        v.click(NS(x=100, y=1, state=0))
        self.assertFalse(self.calls)
        v.activate()
        self.assertEqual(self.calls.pop(), ("active", "0"))
        v.click(NS(x=5, y=v.rh+1, state=0))
        v.activate()
        v.select_group(1)
        v.balance()
        v.activate()
        self.assertFalse(self.calls)
        v.select_group(0)
        self.c.switching = True
        v.balance()
        self.assertFalse(self.calls)
        self.c.switching = False
        v.balance()
        self.assertEqual(self.calls.pop(), ("RoundRobin", "0", "1"))
        v.strategy_box.current(1)
        v.balance()
        self.assertEqual(self.calls.pop(), ("Random", "0", "1"))
        v.undo()
        self.assertEqual(self.calls.pop(), "undo")
        v.render.set(True)
        v.render_changed()
        self.assertTrue(self.c.render_gemini)

    def test_drag_lock_and_release(self):
        v = self.view
        v.selected = {"10"}
        start = NS(x=160, y=145, state=0)
        v.list_pointer_down(start)
        v.list_pointer_move(NS(x=164, y=120))
        self.assertEqual(v.top, 25)
        v.list_pointer_up(start)
        self.assertEqual(v.top, 0)
        self.assertEqual(v.selected, {"10"})
        for wide in (False, True):
            v.full = v.body.winfo_width() + (200 if wide else 0)
            v.list_pointer_down(start)
            v.list_pointer_up(NS(x=55, y=140))
            self.assertEqual(v.selected, {"10"})
            self.assertEqual(v.left, 105 if wide else 0)
        v.list_pointer_down(start)
        v.list_pointer_up(NS(x=140, y=-50))
        self.assertEqual(v.top, 195)
        self.assertEqual(v.left, 105)
        self.assertEqual(v.selected, {"10"})

    @patch("desktop.Desktop.details")
    def test_tap_double_and_selection(self, details):
        v = self.view

        def tap(row, x=120, double=False, state=0):
            y = row*v.rh+3
            v.list_pointer_down(NS(x=x, y=y, state=state), double)
            v.list_pointer_up(NS(x=x+1, y=y+1))

        tap(1)
        tap(1, double=True)
        details.assert_called_once()
        tap(2, 10)
        tap(2, 10, True)
        self.assertEqual(v.selected, {"1", "2"})
        tap(4, state=1)
        self.assertEqual(v.selected, {"1", "2", "3", "4"})
        tap(1, state=4)
        self.assertEqual(v.selected, {"2", "3", "4"})
        tap(2, double=True)
        self.assertEqual(v.selected, {"2"})
        details.assert_called_once()
        self.assertFalse(self.calls)

    def test_precision_wheel_and_hit_test(self):
        v = self.view
        v.mac = False
        v.wheel(NS(delta=0))
        self.assertEqual(v.top, 0)
        v.wheel(NS(delta=-15))
        self.assertGreater(v.top, 0)
        self.assertLess(v.top, v.rh)
        v.click(NS(x=150, y=v.rh-1, state=0))
        self.assertEqual(v.selected, {"1"})
        v.refresh()
        v.draw()
        self.assertEqual(v.row_at(v.rh-1), 1)
        v.wheel(NS(delta=120))
        self.assertEqual(v.top, 0)
        v.wheel(NS(delta=-120))
        self.assertEqual(v.offset, 2)
        v.full += 500
        v.wheel(NS(delta=-120), horizontal=True)
        self.assertEqual(v.left, 2*v.rh)
        v.mac = True
        v.wheel(NS(delta=-1))
        self.assertTrue(2*v.rh < v.top < 3*v.rh)
        v.scroll("moveto", 1)
        self.assertEqual(v.top, len(v.rows)*v.rh-v.body.winfo_height())

    def test_release_after_reorder(self):
        v = self.view
        event = NS(x=120, y=5, state=0)
        v.list_pointer_down(event)
        v.rows.reverse()
        v.list_pointer_up(event)
        self.assertFalse(v.selected)

    def test_alias_fallback_is_display_only(self):
        v = self.view
        v.window_system = "x11"
        p = self.c.profiles[0]
        p.name = "🇺🇸美国🚀01 | 高速专线"
        v.column_widths["name"] = 400
        v.current, v.selected = p.id, {p.id}
        # 同一台机器上，正文和详情的彩色字形会分别报告极大宽度和零宽。
        for key, width in (("body", 15000), ("small", 0), ("title", 0)):
            f = v.fonts[key]
            def measure(text, original=f.measure, broken=width):
                return broken if "🚀" in text else original(text)
            self.enterContext(patch.object(f, "measure", measure))
        v.refresh()
        v.draw()
        expected = "🇺🇸美国[火箭]01 | 高速专线"
        self.assertIn(expected, [v.body.itemcget(i, "text") for i in v.body.find_all()
                                 if v.body.type(i) == "text"])
        v.details()
        self.assertEqual(v.info.get("1.0", "1.end"), expected)
        self.assertIn("01", v.hint.cget("text"))
        v.search.set("🚀01")
        v.refresh(True)
        self.assertEqual(v.rows, [p])
        self.assertEqual(p.name, "🇺🇸美国🚀01 | 高速专线")
        self.assertFalse(self.calls)

    def test_alias_preserves_healthy_symbols_and_fits_long_names(self):
        v = self.view
        v.window_system = "x11"
        text = "测试🚀17"
        with patch.object(v.fonts["body"], "measure", return_value=20):
            self.assertEqual(v.name_cell(text, 100, False), (text, "body"))
        name = "测试专线 " * 5 + "17"
        for key, size in (("body", 14), ("small", 13), ("compact", 12), ("bold", 14), ("tag", 12)):
            self.enterContext(patch.object(v.fonts[key], "measure", lambda s, w=size: len(s)*w))
            active = key in ("bold", "tag")
            self.assertEqual(v.name_cell(name, len(name)*size, active), (name, key))
        short, key = v.name_cell(name, 120, False)
        self.assertEqual(key, "body")
        self.assertTrue(short.endswith("…"))
        self.assertLessEqual(v.fonts[key].measure(short), 120)
        v.current = "0"
        self.c.profiles[0].name = name
        v.details()
        self.assertEqual(v.info.get("1.0", "1.end"), name)

    def test_resize_reset_and_compact_options(self):
        v = self.view
        v.resize(NS(widget=self.root, height=v.u(560)))
        self.assertFalse(v.options_panel.winfo_manager())
        v.settings_btn.invoke()
        self.assertTrue(v.options_panel.winfo_manager())
        v.resize(NS(widget=self.root, height=v.u(540)))
        self.assertTrue(v.options_panel.winfo_manager())
        x, w, _ = next(col for col in v.cols if col[2] == "name")
        v.header_click(NS(x=x+w, x_root=x+w))
        v.header_release(NS(x=x+w+300, x_root=x+w+300))
        v.draw()
        path = self.data / "column-widths.json"
        self.assertEqual(json.loads(path.read_text()), {"name": round((w+300)/v.scale)})
        self.assertGreater(v.full, v.body.winfo_width())
        x, w, _ = next(col for col in v.cols if col[2] == "name")
        v.header_reset(NS(x=x+w))
        self.assertEqual(json.loads(path.read_text()), {})
        self.assertIsNone(v.sort_key)

    def test_network_check_locks_keyboard_actions(self):
        v = self.view
        v.selected = {"1"}
        v.network_request = object()
        v.activate()
        v.undo()
        self.assertFalse(self.calls)

    def test_theme_persists_without_resetting_widgets(self):
        v = self.view
        v.selected = {"3"}
        v.current = "3"
        v.details()
        v.review()
        v.offset = 20
        body = v.body
        settings = self.data / "ui.json"
        columns = self.data / "column-widths.json"
        columns.write_text('{"name": 300, "score": 0, "ignored": 12}')
        for dark in (True, False):
            v.dark.set(dark)
            v.change_theme()
            self.assertEqual(json.loads(settings.read_text()), {"dark": dark})
            self.assertIs(v.body, body)
            self.assertTrue(v.dialog.winfo_exists())
            self.assertEqual(v.selected, {"3"})
            self.assertEqual(v.offset, 20)
            other = tk.Tk()
            other.withdraw()
            try:
                restored = Desktop(other, self.c)
                self.assertIs(restored.dark.get(), dark)
                self.assertEqual(restored.body["bg"], v.body["bg"])
                self.assertEqual(restored.column_widths, {"name": 300})
            finally:
                for task in other.tk.splitlist(other.tk.call("after", "info")):
                    other.after_cancel(task)
                other.destroy()

    @patch("desktop.messagebox.showwarning")
    def test_theme_save_error_is_visible(self, warning):
        with patch("preferences.save", side_effect=PermissionError):
            self.view.dark.set(True)
            self.view.change_theme()
        warning.assert_called_once()
        self.assertTrue(self.view.dark.get())

    def test_refresh_theme_and_endpoint_filter(self):
        v = self.view
        self.c.results["0"] = {SITES[0]: {"state":"partial", "checks":[{"state":"region"}]}}
        v.categories.current(2)
        v.filter_changed(False)
        self.assertEqual([p.id for p in v.rows], ["0"])
        v.categories.current(0)
        v.filter_changed(False)
        v.offset = 35
        v.selected = {"32"}
        self.c.active_id = "3"
        v.tick()
        self.assertEqual(v.offset, 35)
        self.assertEqual(v.selected, {"32"})
        v.address.set(True)
        v.draw()
        self.assertIn("server", [key for x, w, key in v.cols])
        v.dark.set(True)
        v.change_theme()
        self.root.update_idletasks()
        self.assertEqual(v.selected, {"32"})
        self.assertFalse(self.calls)
