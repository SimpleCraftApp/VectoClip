import json
import runpy
import tempfile
import unittest
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
from unittest.mock import patch

import numpy as np

from benchmark import metrics
from fixture import create
from stage0 import analyze, atomic_json


class FixedScores:
    """Test double used only for media and ranking unit tests."""

    def score(self, images):
        return np.tile([0.75, 0.25], (len(images), 1)), 0.0, 0.0


class Stage0Tests(unittest.TestCase):
    def test_generated_media_and_quiet_scene_sampling(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "fixture.mp4"
            create(path)
            result = analyze(path, FixedScores(), ["highlight", "ordinary"], 0.75, 3, 12, 0.25)
            self.assertAlmostEqual(result["media"]["duration_s"], 12)
            self.assertFalse(result["media"]["has_audio"])
            self.assertEqual(result["scene_starts_s"], [0, 3, 6, 9])
            self.assertGreaterEqual(result["samples"], 16)
            self.assertTrue(any(6 <= c["timestamp_s"] < 9 for c in result["candidates"]))
            ordered = sorted(result["candidates"], key=lambda candidate: candidate["start_s"])
            for left, right in zip(ordered, ordered[1:]):
                self.assertLessEqual(left["end_s"], right["start_s"])

    def test_one_annotation_can_only_score_once(self):
        clip = {"start_s": 1, "end_s": 3}
        result = metrics([clip, clip], [clip, {"start_s": 4, "end_s": 5}])
        self.assertEqual(result["recall"], 0.5)
        self.assertEqual(result["average_precision_at_k"], 0.5)

    def test_interrupted_publication_preserves_previous_report(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "result.json"
            atomic_json(path, {"state": "completed"})
            with self.assertRaises(ValueError):
                atomic_json(path, {"bad": float("nan")})
            self.assertEqual(json.loads(path.read_text()), {"state": "completed"})
            self.assertEqual(list(path.parent.iterdir()), [path])

    def test_invalid_media_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(FileNotFoundError):
                analyze(Path(directory) / "missing.mp4", FixedScores(),
                        ["highlight", "ordinary"], 1, 2, 4, 0.25)

    def test_cli_interrupt_exits_with_cancellation_status(self):
        import signal

        with patch("argparse.ArgumentParser.parse_args", side_effect=KeyboardInterrupt), \
                patch.object(signal, "signal"), redirect_stderr(StringIO()) as stderr:
            with self.assertRaises(SystemExit) as exit_status:
                runpy.run_path(str(Path(__file__).with_name("stage0.py")), run_name="__main__")
            self.assertEqual(exit_status.exception.code, 130)
            self.assertIn("Analysis canceled.", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
