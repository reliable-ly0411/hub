from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from table_layout import columns, COLUMN_MIN


class LayoutTest(unittest.TestCase):
    def test_default_columns_fit_at_fractional_scale(self):
        for scale in (.95, 1, 1.25, 1.5, 1.905, 2):
            for width in (795, 885, 1050, 1210):
                view = round(width * scale)
                layout = columns(view, scale, False, {})
                self.assertEqual(sum(w for _, _, w in layout), view)
                self.assertEqual([k for k, _, _ in layout][-3:], ["Gemini", "ChatGPT", "GitHub"])
                for k, _, w in layout[1:]:
                    self.assertGreaterEqual(w, round(COLUMN_MIN[k] * scale))

    def test_custom_columns_keep_width_and_can_scroll(self):
        custom = {"name": 450, "server": 220, "Gemini": 115}
        widths = {key: w for key, _, w in columns(910, 1.5, True, custom)}
        self.assertGreater(sum(widths.values()), 910)
        for k in custom:
            self.assertEqual(widths[k], round(1.5 * custom[k]))
        self.assertNotIn("server", [k for k, _, _ in columns(800, 1, False, custom)])
