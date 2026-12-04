"""Checkpointed candidate inference and post-reasoning highlight selection."""
from collections import defaultdict
from contextlib import closing, contextmanager
from dataclasses import asdict
import json
from pathlib import Path
import sqlite3
from time import perf_counter
from uuid import uuid4

import av
from PIL import Image

from stage0 import atomic_json, digest, peak_ram
from .advisory import advisory_rankings, diverse_select
from .candidates import validate_profile
from .engine import assert_unchanged, identify
from .handoff import extract
from .media import SECOND
from .reasoning import InvalidReasoning, SCHEMA_VERSION, evidence_instruction, parse, prompt_identity
from .retrieval import union_duration
from .scoring import overlap
from .storage import json_string, key, writer_lock


@contextmanager
def cache(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with writer_lock(path.with_name(path.name + ".lock")), closing(sqlite3.connect(path)) as connection:
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("PRAGMA synchronous=FULL")
        connection.executescript("""
            CREATE TABLE IF NOT EXISTS reasoning_v1 (id TEXT PRIMARY KEY, document TEXT, checksum TEXT);
            CREATE TABLE IF NOT EXISTS generations_v1
              (id TEXT, attempt INTEGER, raw TEXT, error TEXT, timings TEXT, PRIMARY KEY(id, attempt));
        """)
        yield connection


def frame_bundle(path, plan, candidate, source, identified, profile, check):
    start, end = candidate["context_start_s"], candidate["context_end_s"]
    sampling = [start, end, profile.frames, profile.edge, profile.sampling, 1]
    if profile.sampling == "adaptive":
        sampling.extend([2, candidate["start_s"], candidate["end_s"]])
    frame_key = key([plan["source_sha256"], plan["media"]["video_stream"],
                     plan["media"]["origin_us"], sampling, av.__version__])
    folder = path / frame_key
    if folder.is_dir():
        try:
            manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
            checksum = manifest.pop("manifest_sha256")
            frames = manifest["frames"]
            valid = (checksum == key(manifest) and manifest["source_sha256"] == plan["source_sha256"] and
                     0 < len(frames) <= profile.frames and
                     all(row["file"] == f"frame-{i:02}.jpg" and
                         start <= row["timestamp_s"] < end and
                         digest(folder / row["file"]) == row["sha256"]
                         for i, row in enumerate(frames, 1)))
            if valid and all(a["timestamp_s"] < b["timestamp_s"] for a, b in zip(frames, frames[1:])):
                return folder, frames, True
        except (OSError, ValueError, KeyError, TypeError):
            pass
        # Leave the damaged artifact available for inspection.
        folder.rename(path / f"{frame_key}.damaged-{uuid4().hex[:8]}")
    bundle = extract(plan, candidate["id"], source, folder, profile.frames, profile.edge, check,
                     identified=identified, adaptive=profile.sampling == "adaptive")
    return folder, bundle["frames"], False


def cached_reason(connection, answer_key, candidate_id):
    row = connection.execute("SELECT document,checksum FROM reasoning_v1 WHERE id=?", (answer_key,)).fetchone()
    if row is None:
        return None
    try:
        result = json.loads(row[0])
        if result["reasoning_version"] == SCHEMA_VERSION and key(result) == row[1]:
            return dict(result, candidate_id=candidate_id)
    except (ValueError, KeyError, TypeError):
        pass
    with connection:
        connection.execute("DELETE FROM reasoning_v1 WHERE id=?", (answer_key,))
    return None


def rank_candidates(candidates, observations):
    ordered = sorted(candidates, key=lambda c: (-c["relevance"], c["timestamp_s"], c["id"]))
    rankings = {"clip": ordered, "vlm": [], "hybrid": [], "refined": []}
    looked_up = {entry["candidate_id"]: entry.get("result") for entry in observations}
    for i, item in enumerate(ordered):
        reasoning = looked_up.get(item["id"])
        if (not reasoning or not reasoning["sufficient"] or
                reasoning["category"] in ("ordinary", "insufficient") or reasoning["relevance"] < 1):
            continue
        clip_rank = 1. - i / max(1, len(ordered))
        context_rank = reasoning["relevance"] / 4.
        hybrid = .30 * clip_rank + .70 * context_rank
        candidate = dict(item, category=reasoning["category"], visual_relevance=item["relevance"])
        rankings["vlm"].append(dict(candidate, relevance=context_rank))
        rankings["hybrid"].append(dict(candidate, relevance=hybrid))
        rankings["refined"].append(dict(candidate, relevance=hybrid,
                                        start_s=reasoning["clip"]["start_s"], end_s=reasoning["clip"]["end_s"]))
    for name in ("vlm", "hybrid", "refined"):
        rankings[name].sort(key=lambda item: (-item["relevance"], -item["visual_relevance"],
                                              item["timestamp_s"], item["id"]))
    return rankings


def select(ranked, duration, fraction, category=None):
    limit = duration * fraction
    selected = []
    intervals = []
    by_category = defaultdict(list)

    def add(candidate, ceiling, category_ceiling):
        if category and candidate["category"] != category:
            return False
        if any(overlap(candidate, earlier) >= .40 for earlier in selected):
            return False
        interval = candidate["start_s"], candidate["end_s"]
        lane = by_category[candidate["category"]]
        if (union_duration([*intervals, interval]) <= ceiling + 1e-9 and
                union_duration([*lane, interval]) <= category_ceiling + 1e-9):
            selected.append(candidate)
            intervals.append(interval)
            lane.append(interval)
            return True
        return False

    if category is None:
        for candidate in ranked:
            if candidate["category"] in ("emotional", "cinematic") and add(candidate, limit * .20, limit):
                break
        if len({candidate["category"] for candidate in ranked}) > 1:
            for candidate in ranked:
                add(candidate, limit, limit * .60)
    for candidate in ranked:
        add(candidate, limit, limit)
    return sorted(selected, key=lambda candidate: (-candidate["relevance"], candidate["timestamp_s"],
                                                    candidate["id"]))


def run(plan, source, db_path, provider, profile, custom, check, progress, *,
        fraction=.10, category=None, raw_output=None, mode="refined", prompt_style="legacy", selector="greedy"):
    validate_profile(profile)
    if plan.get("plan_version") != 1 or len(plan["candidates"]) > profile.candidates:
        raise ValueError("Candidate plan is invalid or exceeds the contextual profile")
    if not 0 < fraction <= 1:
        raise ValueError("Final duration fraction must be greater than zero and at most one")
    if custom and len(custom) > 512:
        raise ValueError("Custom search may contain at most 512 characters")
    prompt_version = prompt_identity(prompt_style, custom)
    began = perf_counter()
    progress("identify", 0, None)
    identified = identify(source, check)
    if identified[0] != plan["source_sha256"]:
        raise ValueError("Source contents differ from the candidate plan")
    timings = {"extraction_s": 0., "inference_s": 0., "cache_hits": 0, "frame_cache_hits": 0,
               "generation_attempts": 0}
    observations, raw_keys = [], set()
    bundles = db_path.with_name(db_path.name + "-frames")
    try:
        with cache(db_path) as connection:
            for index, candidate in enumerate(plan["candidates"], 1):
                check()
                assert_unchanged(source, identified[1])
                entry = {"candidate_id": candidate["id"], "state": "invalid", "attempts": []}
                progress("extraction", index - 1, len(plan["candidates"]), candidate_id=candidate["id"])
                started = perf_counter()
                try:
                    folder, frames, reused = frame_bundle(
                        bundles, plan, candidate, source, identified, profile, check)
                except (OSError, av.FFmpegError, ValueError) as error:
                    assert_unchanged(source, identified[1])
                    entry.update(state="unreadable", error=str(error))
                    observations.append(entry)
                    progress("context", index, len(plan["candidates"]), candidate_id=candidate["id"],
                             state=entry["state"], error=str(error))
                    continue
                timings["extraction_s"] += perf_counter() - started
                timings["frame_cache_hits"] += reused
                answer_key = key({
                    "source": plan["source_sha256"], "frames": frames, "identity": provider.identity,
                    "context": [candidate["context_start_s"], candidate["context_end_s"]],
                    "schema": SCHEMA_VERSION, "prompt": prompt_version,
                    "custom": custom, "max_new_tokens": profile.new_tokens,
                })
                raw_keys.add(answer_key)
                entry.update(cache_key=answer_key, frames=frames)
                reasoning = cached_reason(connection, answer_key, candidate["id"])
                if reasoning is not None:
                    timings["cache_hits"] += 1
                    entry.update(state="cached", result=reasoning)
                else:
                    progress("inference", index - 1, len(plan["candidates"]), candidate_id=candidate["id"])
                    images = []
                    for frame in frames:
                        with Image.open(folder / frame["file"]) as image:
                            images.append(image.convert("RGB"))
                    for attempt in (1, 2):
                        check()
                        started = perf_counter()
                        text, breakdown = provider.generate(
                            evidence_instruction(frames, custom, attempt > 1, prompt_style), frames, images,
                            profile.new_tokens, check)
                        timings["inference_s"] += perf_counter() - started
                        timings["generation_attempts"] += 1
                        failure = None
                        try:
                            reasoning = parse(text, candidate, frames, provider.identity, bool(custom),
                                              compact=prompt_style != "legacy")
                        except InvalidReasoning as error:
                            failure = str(error)
                        with connection:
                            if attempt == 1:
                                connection.execute("DELETE FROM generations_v1 WHERE id=?", (answer_key,))
                            connection.execute("INSERT OR REPLACE INTO generations_v1 VALUES (?, ?, ?, ?, ?)",
                                               (answer_key, attempt, text, failure, json_string(breakdown)))
                            if failure is None:
                                connection.execute("INSERT OR REPLACE INTO reasoning_v1 VALUES (?, ?, ?)",
                                                   (answer_key, json_string(reasoning), key(reasoning)))
                        entry["attempts"].append(dict(breakdown, error=failure))
                        if failure is None:
                            entry.update(state="validated", result=reasoning)
                            break
                observations.append(entry)
                progress("context", index, len(plan["candidates"]), candidate_id=candidate["id"],
                         state=entry["state"])
            check()
            assert_unchanged(source, identified[1])
            if raw_output is not None:
                raw = [dict(zip(("key", "attempt", "raw", "error", "timings"), row, strict=True))
                       for answer_key in sorted(raw_keys) for row in connection.execute(
                           "SELECT * FROM generations_v1 WHERE id=? ORDER BY attempt", (answer_key,))]
                atomic_json(raw_output, raw)
        execution = provider.execution()
    finally:
        provider.close()
    ranked = rank_candidates(plan["candidates"], observations)
    visual = plan.get("visual_candidates", plan["candidates"])
    query_match = bool(custom) and any(query["name"] == "custom" and tuple(query["positive"]) == (custom,)
                                       for query in plan.get("search", {}).get("categories", ()))
    ranked.update(advisory_rankings(visual, plan["candidates"], observations,
                                    custom=bool(custom), visual_query_matches=query_match))
    duration = plan["media"]["duration_s"]
    selected = (diverse_select(ranked[mode], duration * fraction, category) if selector == "diverse"
                else select(ranked[mode], duration, fraction, category))
    timings.update(elapsed_s=perf_counter() - began, peak_ram_bytes=peak_ram())
    return {"schema_version": 1, "source_sha256": plan["source_sha256"], "job_id": plan["job_id"],
            "media": plan["media"], "pool_kind": plan["pool_kind"], "reviewed": len(observations),
            "observations": observations, "rankings": ranked, "model": provider.identity,
            "execution": execution, "run": timings, "final_fraction": fraction,
            "profile": {name: value for name, value in asdict(profile).items() if name != "radius"},
            "context_radius_s": plan.get("context_radius_s"),
            "prompt_version": prompt_version, "custom_query": custom,
            "selection_ranking": mode, "selection_category": category, "selector": selector,
            "candidates": selected}
