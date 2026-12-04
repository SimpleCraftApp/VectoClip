from contextlib import closing
from dataclasses import replace
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from fixture import create
from stage2b_diagnostics import inspect
from test_stage1 import CONFIG, TestProvider, noop
from vectoclip.advisory import advisory_rankings, diverse_select
from vectoclip.candidates import ContextProfile, adaptive_plan, plan
from vectoclip.contextual import rank_candidates, run, select
from vectoclip.engine import analyze
from vectoclip.handoff import frame_deadlines
from vectoclip.reasoning import InvalidReasoning, parse
from vectoclip.retrieval import Policy, union_duration
from vectoclip.scoring import categories
from vectoclip.storage import project
from vectoclip.vlm import video_clock


REPLY = {"category": "emotional", "alternatives": ["cinematic"], "event": "Hands meet.",
         "change": "The hands move closer.", "significance": "A quiet gesture.", "negative": "No face visible.",
         "relevance": 3, "sufficient": True, "support": [1], "evidence": [1, 1], "clip": [1, 1]}
PROFILE = ContextProfile(4, 4, 128, 2., "adaptive", 128)


class FakeVLM:
    identity = {"fixture": "test double"}

    def __init__(self, replies=()):
        self.replies = iter(replies)
        self.calls = 0
        self.closed = False

    def generate(self, text, frames, images, max_new_tokens, check):
        self.calls += 1
        return next(self.replies, json.dumps(REPLY)), {"generated_tokens": 12}

    def execution(self):
        return {"fixture": True}

    def close(self):
        self.closed = True


class ContextTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.source = self.root / "fixture.mp4"
        self.db = self.root / "visual.sqlite3"
        self.context = self.root / "context.sqlite3"

    def visual(self):
        create(self.source)
        query = categories("custom", ["highlight"]), "temporal", 20, 1., 1.5, Policy()
        with project(self.db) as connection:
            return analyze(connection, self.source, CONFIG, TestProvider(), False, query,
                           self.root / "visual.json", noop, noop)

    def planned(self, broad=True):
        report = self.visual()
        with project(self.db, writable=False) as connection:
            return plan(connection, report, PROFILE, broad=broad)

    def test_schema_rejects_bad_frame_citations_and_inconsistent_category(self):
        frames = [{"timestamp_s": t, "source_pts": i, "source_time_base": "1/10"}
                  for i, t in enumerate([.1, .9, 1.7], 1)]
        candidate = {"id": "x", "context_start_s": 0, "context_end_s": 2}
        result = parse(json.dumps(REPLY), candidate, frames, {})
        self.assertEqual(result["support"][0]["timestamp_s"], .1)
        self.assertGreater(result["clip"]["end_s"], result["clip"]["start_s"])
        for broken in (dict(REPLY, support=[4]), dict(REPLY, evidence=[3, 1]),
                       dict(REPLY, category="unknown"), dict(REPLY, category="ordinary"),
                       dict(REPLY, category="custom"),
                       dict(REPLY, clip=[2, 3]), dict(REPLY, relevance=True)):
            with self.assertRaises(InvalidReasoning):
                parse(json.dumps(broken), candidate, frames, {})
        custom = parse(json.dumps(dict(REPLY, category="custom")), candidate, frames, {}, custom=True)
        self.assertEqual(custom["category"], "custom")

    def test_hardware_error_is_reported_and_not_retried(self):
        original = self.planned()
        provider = FakeVLM()

        def unsupported(*unused):
            raise RuntimeError("Unsupported operator on requested device")

        provider.generate = unsupported
        with self.assertRaisesRegex(RuntimeError, "requested device"):
            run(original, self.source, self.context, provider, PROFILE, None, noop, noop)
        self.assertTrue(provider.closed)

    def test_plan_diagnostic_does_not_budget_before_inference(self):
        report = self.visual()
        labels = {"windows": [{"start_s": 0., "end_s": 12.}],
                  "highlights": [{"start_s": 3., "end_s": 5., "category": "action"}]}
        with project(self.db, writable=False) as connection:
            diag = inspect(connection, report, labels, [3, 8])
            broad = plan(connection, report, PROFILE)
            budgeted = dict(report, search={"policy": {"budget_fraction": .1}})
            with self.assertRaisesRegex(ValueError, "100% duration"):
                plan(connection, budgeted, PROFILE)
        self.assertLessEqual(len(broad["candidates"]), PROFILE.candidates)
        self.assertTrue(diag["events"][0]["sampled"])
        self.assertIn("context", diag["events"][0]["pool"]["8"])
        self.assertEqual(diag["ideal_nonoverlapping_clip_count"]["0.1"], 1)

    def test_retries_resume_and_checksum_repair(self):
        plan_document = self.planned()
        self.assertGreaterEqual(len(plan_document["candidates"]), 2)
        first = FakeVLM(["truncated response", json.dumps(REPLY)])

        def stop(phase, index, _total, **_details):
            if phase == "context" and index == 1:
                raise KeyboardInterrupt

        with self.assertRaises(KeyboardInterrupt):
            run(plan_document, self.source, self.context, first, PROFILE, None, noop, stop)
        self.assertEqual(first.calls, 2)
        self.assertTrue(first.closed)
        second = FakeVLM()
        result = run(plan_document, self.source, self.context, second, PROFILE, None, noop, noop)
        self.assertEqual(result["run"]["cache_hits"], 1)
        self.assertEqual(second.calls, len(plan_document["candidates"]) - 1)
        warm = FakeVLM()
        repeated = run(plan_document, self.source, self.context, warm, PROFILE, None, noop, noop)
        self.assertEqual(warm.calls, 0)
        self.assertEqual(repeated["rankings"], result["rankings"])
        with closing(sqlite3.connect(self.context)) as db, db:
            db.execute("UPDATE reasoning_v1 SET document='{}' WHERE id=(SELECT MIN(id) FROM reasoning_v1)")
        repair = FakeVLM()
        repaired = run(plan_document, self.source, self.context, repair, PROFILE, None, noop, noop)
        self.assertEqual(repair.calls, 1)
        self.assertEqual(repaired["rankings"], result["rankings"])
        folder = self.context.with_name(self.context.name + "-frames")
        next(folder.glob("*/frame-01.jpg")).write_bytes(b"damaged image")
        frame_repair = FakeVLM()
        repaired = run(plan_document, self.source, self.context, frame_repair, PROFILE, None, noop, noop)
        self.assertEqual(frame_repair.calls, 0)
        self.assertEqual(repaired["run"]["frame_cache_hits"], len(plan_document["candidates"]) - 1)
        self.assertTrue(list(folder.glob("*.damaged-*")))

    def test_video_clock_uses_exact_offsets_without_cfr_assumption(self):
        stamps = [.042, .299, 1.844]
        clock = video_clock([{"timestamp_s": time} for time in stamps])
        self.assertEqual([i / clock["fps"] for i in clock["frames_indices"]], stamps)

    def test_adaptive_context_preserves_both_sides(self):
        interval = {"start_s": 4, "end_s": 8}
        samples = frame_deadlines(interval, 0, 12_000_000, 10, True)
        self.assertEqual(len(samples), 10)
        self.assertLess(samples[0], 4_000_000)
        self.assertGreater(samples[-1], 8_000_000)
        self.assertEqual(sum(4_000_000 < value < 8_000_000 for value in samples), 8)

    def test_adaptive_budget_keeps_a_prefix_and_retains_visual_fallback_pool(self):
        report = self.visual()
        with project(self.db, writable=False) as connection:
            small = adaptive_plan(connection, report, replace(PROFILE, candidates=2))
            wide = adaptive_plan(connection, report, replace(PROFILE, candidates=12))
        self.assertEqual(small["candidates"], wide["candidates"][:len(small["candidates"])])
        self.assertEqual({c["id"] for c in wide["visual_candidates"]}, {c["id"] for c in report["candidates"]})

    def test_compact_reply_derives_intervals_from_real_frame_citations(self):
        frames = [{"timestamp_s": t, "source_pts": i, "source_time_base": "1/10"}
                  for i, t in enumerate([.1, .9, 1.7], 1)]
        candidate = {"id": "x", "context_start_s": 0, "context_end_s": 2}
        reply = {field: REPLY[field] for field in ("category", "event", "change", "significance", "negative")}
        reply.update(frames=[1, 2])
        validated = parse(json.dumps(reply), candidate, frames, {}, compact=True)
        self.assertEqual(validated["evidence"], {"start_s": .1, "end_s": .9})
        self.assertEqual(validated["support"][1]["source_pts"], 2)
        for broken in (dict(reply, frames=[2, 1]), dict(reply, frames=[1, 5]), dict(reply, relevance=4)):
            with self.assertRaises(InvalidReasoning):
                parse(json.dumps(broken), candidate, frames, {}, compact=True)

    def test_advisory_keeps_original_categories_and_fallback_candidates(self):
        higher = {"id": "h", "start_s": 0., "end_s": 4., "timestamp_s": 2., "category": "emotional", "relevance": .2}
        lower = dict(higher, id="l", start_s=6., end_s=10., timestamp_s=8., category="action", relevance=.1)
        extra = dict(lower, id="x", relevance=0.)
        detailed = dict(REPLY, category="cinematic", support=[{"timestamp_s": 7.}, {"timestamp_s": 9.}],
                        clip={"start_s": 7.9, "end_s": 8.1})
        ordinary = dict(detailed, category="ordinary", relevance=0)
        ranked = advisory_rankings([higher, lower], [higher, lower, extra],
                                   [{"candidate_id": "h", "result": ordinary}, {"candidate_id": "l", "result": detailed}])
        self.assertEqual([item["id"] for item in ranked["bounded"]], ["h", "l"])
        self.assertEqual(ranked["bounded"][1]["category"], "action")
        self.assertEqual(ranked["guarded"][1]["start_s"], 6.)
        self.assertTrue(ranked["bounded"][1]["contextual_support"])
        query = dict(higher, category="custom")
        self.assertEqual(advisory_rankings([query], [], [], custom=True)["bounded"], [])
        unscored = [{"candidate_id": "x", "result": dict(detailed, category="custom")}]
        self.assertEqual([item["id"] for item in advisory_rankings([query], [extra], unscored,
                         custom=True, visual_query_matches=True)["bounded"]], ["h"])

    def test_diverse_selector_respects_unique_time_and_preserves_boundaries(self):
        first = {"id": "a", "start_s": 0., "end_s": 4., "category": "action"}
        duplicate = dict(first, id="b", end_s=3.8)
        second = dict(first, id="c", start_s=4., end_s=6., category="emotional")
        selected = diverse_select([first, duplicate, second], 6.)
        self.assertEqual(selected, [first, second])
        self.assertEqual(diverse_select([first, duplicate, second], 6., "emotional"), [second])

    def test_ranking_abstains_and_applies_budget_only_at_selection(self):
        candidates = [
            {"id": "x", "start_s": 0., "end_s": 2., "timestamp_s": 1., "category": "action", "relevance": .1},
            {"id": "y", "start_s": 2., "end_s": 4., "timestamp_s": 3., "category": "action", "relevance": .05},
        ]
        observations = [{"candidate_id": "x", "result": {"category": "ordinary", "relevance": 0,
                                                         "sufficient": True}},
                        {"candidate_id": "y", "result": {"category": "emotional", "relevance": 3,
                                                         "sufficient": True,
                                                         "clip": {"start_s": 2.5, "end_s": 3.5}}}]
        ranked = rank_candidates(candidates, observations)
        self.assertEqual([item["id"] for item in ranked["clip"]], ["x", "y"])
        self.assertEqual([item["id"] for item in ranked["vlm"]], ["y"])
        self.assertEqual(select(ranked["hybrid"], 10, .10), [])
        self.assertEqual(union_duration([(c["start_s"], c["end_s"])
                                         for c in select(ranked["refined"], 10, .10)]), 1)


if __name__ == "__main__":
    unittest.main()
