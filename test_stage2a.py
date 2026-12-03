import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from fixture import create
from stage2a_eval import evaluate_budget, fit_budget
from test_stage1 import CONFIG, TestProvider, noop
from vectoclip.engine import analyze, rerank
from vectoclip.handoff import extract
from vectoclip.retrieval import Policy, choose, contexts, contrast, duplicate
from vectoclip.scoring import categories
from vectoclip.storage import project
from vectoclip.temporal import sampling_gap


class SemanticRetrievalTests(unittest.TestCase):
    def test_ensemble_rewards_repeated_support_and_contrasts_distractors(self):
        category, = categories("custom", ["strong", "support"], ["routine", "other"], enhanced=True)
        peak_only = {"strong": .30, "support": .10, "routine": .25, "other": .18}
        consistent = {"strong": .30, "support": .24, "routine": .25, "other": .18}
        raised_negative = dict(consistent, routine=.31)
        self.assertGreater(contrast(consistent, category)[0], contrast(peak_only, category)[0])
        self.assertLess(contrast(raised_negative, category)[0], contrast(consistent, category)[0])

    def test_context_window_respects_center_and_allows_cross_shot_evidence(self):
        times = [0, 1_000_000, 4_000_000, 8_000_000, 9_000_000]
        rows = iter([({"time": time, "scene": int(time > 4_000_000)},) for time in times])
        indexed = [(current[0]["time"], [n[0]["time"] for n in past],
                    [n[0]["time"] for n in future]) for current, past, future in contexts(rows)]
        self.assertEqual([row[0] for row in indexed], times)
        self.assertEqual(indexed[2], (4_000_000, [0, 1_000_000], [8_000_000, 9_000_000]))
        self.assertNotIn(0, indexed[4][1])

    def test_distinct_adjacent_events_survive_partial_overlap(self):
        shared = {"category": "action", "scene_start_s": 0.,
                  "evidence": {"positive_prompt": "fight", "visual_margin": .08}}
        left = dict(shared, timestamp_s=2., start_s=0., end_s=4.)
        right = dict(shared, scene_start_s=4., timestamp_s=5., start_s=3., end_s=7.)
        repeated = dict(shared, timestamp_s=5., start_s=4., end_s=6.)
        self.assertFalse(duplicate(left, right))
        self.assertTrue(duplicate(left, repeated))

    def test_fixed_time_budget_does_not_double_charge_overlap(self):
        windows = [{"start_s": 0., "end_s": 20.}]
        candidates = [
            {"start_s": .1, "end_s": 1.8, "timestamp_s": .7, "category": "emotional"},
            {"start_s": 1.5, "end_s": 2., "timestamp_s": 1.8, "category": "emotional"},
            {"start_s": 9., "end_s": 10., "timestamp_s": 9.5, "category": "action"},
        ]
        kept, used, duration = fit_budget(candidates, windows, .10)
        self.assertEqual(kept, candidates[:2])
        self.assertAlmostEqual(used, 1.9)
        self.assertEqual(duration, 20.)
        truth = {"windows": windows, "highlights": [dict(candidates[0]),
                                                     dict(candidates[2], category="emotional")]}
        data = evaluate_budget(candidates, truth, .10)
        self.assertEqual(data["recall"], .5)
        self.assertEqual(data["quiet_hits"], 1)
        self.assertEqual(data["categories"]["emotional"]["false_positives"], 1)

    def test_ambiguity_sampling_keeps_static_cadence(self):
        config = dict(CONFIG, sampling_policy="ambiguity")
        self.assertEqual(sampling_gap(config, 0., 0.), CONFIG["interval_us"])
        self.assertEqual(sampling_gap(config, .03, .06), CONFIG["min_interval_us"])

    def test_quiet_reservation_and_category_duration_limits(self):
        import sqlite3

        selected = categories("auto", overrides={"action": {"budget_share": .5}}, enhanced=True)
        with sqlite3.connect(":memory:") as database:
            database.row_factory = sqlite3.Row
            database.execute("CREATE TABLE retrieval_scores(score, time, category, payload)")
            for start, category, score in [(0., "action", .90), (10., "action", .85),
                                            (20., "action", .80), (30., "emotional", .2)]:
                candidate = {"start_s": start, "end_s": start + 2., "timestamp_s": start + 1.,
                             "category": category, "relevance": score, "scene_start_s": start}
                database.execute("INSERT INTO retrieval_scores VALUES (?, ?, ?, ?)",
                                 (score, start, category, json.dumps(candidate)))
            ranked = choose(database, selected, Policy(.10, .25), 100., 4, noop)
        self.assertEqual([item["category"] for item in ranked], ["action", "action", "emotional"])

    def test_rerank_reuses_stage1_cache_and_extracts_ordered_candidate_frames(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            media, db, output = root / "fixture.mp4", root / "project.sqlite3", root / "result.json"
            create(media)
            baseline = categories("custom", ["highlight"]), "temporal", 10, 1., 1.5
            enhanced = (*baseline, Policy(.30, 0.))
            with project(db) as connection:
                first = analyze(connection, media, CONFIG, TestProvider(), False,
                                baseline, output, noop, noop)
                provider = TestProvider()
                result = rerank(connection, first["job_id"], lambda _: provider,
                                enhanced, output, noop, noop)
            self.assertEqual(provider.images_seen, 0)
            self.assertEqual(provider.texts_seen, 0)
            self.assertEqual(result["handoff_version"], 1)
            first = result["candidates"][0]
            bundle = extract(result, first["id"], media, root / "context", 4, 128, noop)
            stamps = [x["timestamp_s"] for x in bundle["frames"]]
            self.assertTrue(0 < len(stamps) <= 4)
            self.assertEqual(stamps, sorted(set(stamps)))
            self.assertTrue(all(first["context_start_s"] <= t < first["context_end_s"] for t in stamps))
            self.assertEqual(json.loads((root / "context" / "manifest.json").read_text())["schema_version"], 1)
            with self.assertRaises(ValueError):
                extract(result, first["id"], media, root / "context", 4, 128, noop)


if __name__ == "__main__":
    unittest.main()
