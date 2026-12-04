from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from fixture import create
from test_stage1 import CONFIG, TestProvider, make_vfr_audio, noop
from vectoclip.acoustic import stream
from vectoclip.discovery import Discovery, choose, discover, prepare
from vectoclip.engine import analyze
from vectoclip.refinement import Boundaries, consolidate
from vectoclip.retrieval import Policy, union_duration
from vectoclip.review import write_review
from vectoclip.scoring import categories
from vectoclip.storage import project


class Stage2CTests(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.media = self.root / "source.mp4"
        self.database = self.root / "analysis.sqlite3"

    def visual(self, connection, with_audio=False, category="auto"):
        ranking = (categories(category, ["highlight"] if category == "custom" else (), threshold=-1., enhanced=True),
                   "temporal", 60, 1.5, 2., Policy())
        return analyze(connection, self.media, CONFIG, TestProvider(), with_audio, ranking,
                       self.root / "visual.json", noop, noop)

    def test_relative_cues_ignore_steady_loudness_and_reset_across_gap(self):
        bins = [{"bin": i, "rms": .25, "flux": .04, "onset": .005, "silence": 0., "coverage": 1.}
                for i in range(10)]
        self.assertLess(max(c["strength"] for c in stream(bins)), .1)
        bins[5] = dict(bins[5], rms=.5, flux=.5, onset=.4)
        maximum = max(stream(bins), key=lambda c: c["strength"])
        self.assertEqual(maximum["time_s"], 2.75)
        self.assertGreater(maximum["transient"], .6)
        gap = list(stream([*bins[:3], *[dict(row, bin=i + 12) for i, row in enumerate(bins[3:])]]))
        self.assertTrue(all(c["time_s"] not in (6.25, 6.75) for c in gap))

    def test_silent_fallback_preserves_the_visual_pool_and_scores(self):
        create(self.media)
        with project(self.database) as connection:
            visual = self.visual(connection, True)
            baseline, _, _ = discover(connection, visual, Discovery(), noop)
            assisted, _, audio = discover(connection, visual, Discovery(mode="multimodal"), noop)
            self.assertEqual(audio["state"], "missing")
            self.assertEqual(baseline, assisted)
            self.assertLessEqual({c["id"] for c in visual["candidates"]}, {c["id"] for c in assisted})

    def test_audio_contribution_does_not_add_uncorroborated_custom_results(self):
        self.media = self.root / "audio.mkv"
        make_vfr_audio(self.media)
        with project(self.database) as connection:
            visual = self.visual(connection, True, "custom")
            sound, _, audio = discover(connection, visual, Discovery(mode="multimodal", category="custom"), noop)
            off, _, _ = discover(connection, visual, Discovery(mode="multimodal", category="custom", audio_weight=0.), noop)
            self.assertIn(audio["state"], ("available", "partial"))
            self.assertTrue(sound)
            self.assertEqual({c["id"] for c in sound}, {c["id"] for c in off})
            self.assertTrue(all(c["category"] == "custom" for c in sound))
            with connection:
                connection.execute("DELETE FROM audio WHERE job=?", (visual["job_id"],))
            fallback, _, invalid = discover(connection, visual, Discovery(mode="multimodal", category="custom"), noop)
            self.assertEqual(invalid["state"], "cache_incomplete")
            self.assertEqual(fallback, off)

    def test_clip_bounds_keep_event_and_respect_output_limits(self):
        create(self.media)
        with project(self.database) as connection:
            visual = self.visual(connection)
            ranked, job, _ = discover(connection, visual, Discovery(), noop)
            settings = Boundaries(minimum=1.5, maximum=6.)
            refined = prepare(ranked, connection, job, settings, audio=False, check=noop)
            self.assertTrue(refined)
            for c in refined:
                self.assertLessEqual(c["start_s"], c["event_start_s"])
                self.assertLessEqual(c["event_end_s"], c["end_s"])
                self.assertGreaterEqual(c["end_s"] - c["start_s"], 1.5 - 1e-9)
                self.assertLessEqual(c["end_s"] - c["start_s"], 6. + 1e-9)
                self.assertIn("original_start_s", c)
            self.assertTrue(all(len(choose(refined, 6., 1, mode, True)) <= 1 for mode in ("greedy", "diverse")))
            picked = choose(refined, 6., 10, "diverse", True)
            self.assertLessEqual(union_duration([(c["start_s"], c["end_s"]) for c in picked]), 6. + 1e-9)
            short = prepare(ranked, connection, job, replace(settings, minimum=.25, maximum=.5), audio=False, check=noop)
            self.assertTrue(all(c["event_end_s"] - c["event_start_s"] <= .5 for c in short))

    def test_consolidation_preserves_both_event_intervals(self):
        first = dict(id="first", start_s=2., end_s=5., category="action", event_start_s=2.5, event_end_s=4.)
        second = dict(first, id="second", start_s=3., end_s=6., event_end_s=5.)
        self.assertEqual(len(consolidate([first, second], 3.5)), 2)
        result = consolidate([first, second], 4.)[0]
        self.assertEqual((result["start_s"], result["end_s"], result["event_end_s"]), (2., 6., 5.))
        self.assertEqual(result["component_ids"], ["first", "second"])

    def test_review_checks_source_and_embeds_inert_report_data(self):
        create(self.media)
        with project(self.database) as connection:
            visual = self.visual(connection)
        report = self.root / "editorial.json"
        output = self.root / "review.html"
        candidate = dict(visual["candidates"][0], id="</script><script>bad</script>")
        report.write_text(json.dumps(dict(visual, editorial_version=1, candidates=[candidate], ranked=[candidate])))
        write_review(report, self.media, output, noop)
        text = output.read_text(encoding="utf-8")
        self.assertIn("<title>Clip review", text)
        self.assertNotIn("<script>bad</script>", text)
        wrong = self.root / "different.mp4"
        wrong.write_bytes(b"different")
        with self.assertRaisesRegex(ValueError, "differ"):
            write_review(report, wrong, output, noop)
