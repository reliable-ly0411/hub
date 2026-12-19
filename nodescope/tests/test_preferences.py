import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import preferences


class PreferenceTests(unittest.TestCase):
    def test_invalid_json_and_failed_replace(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "data/ui.json"
            self.assertEqual(preferences.load(path), {})
            for data in ("[1]", "{", "null"):
                preferences.save(path, {"dark": False})
                path.write_text(data)
                self.assertEqual(preferences.load(path), {})
            preferences.save(path, {"dark": True})
            with patch.object(Path, "replace", side_effect=PermissionError), self.assertRaises(OSError):
                preferences.save(path, {"dark": False})
            self.assertEqual(json.loads(path.read_text()), {"dark": True})
            self.assertEqual(list(path.parent.iterdir()), [path])
