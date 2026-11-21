"""Ensure final-test choices cannot be overwritten after feedback disclosure."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.final_model_evaluation import freeze_plan


class FinalSelectionTests(unittest.TestCase):
    def test_final_configuration_is_written_then_only_exact_replays_are_allowed(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "plan.json"
            original = {"ease_regularization": 50, "tv_model": "training-only choice"}
            freeze_plan(path, original)
            freeze_plan(path, dict(original))
            self.assertEqual(json.loads(path.read_text(encoding="utf-8")), original)
            with self.assertRaises(ValueError):
                freeze_plan(path, {**original, "ease_regularization": 100})
            self.assertEqual(json.loads(path.read_text(encoding="utf-8")), original)


if __name__ == "__main__":
    unittest.main()
