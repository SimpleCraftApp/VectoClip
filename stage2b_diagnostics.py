"""Measure attainable recall before contextual inference. Annotation-only code."""
import argparse
from dataclasses import replace
from itertools import accumulate
import json
from pathlib import Path

from stage0 import atomic_json
from stage2a_eval import BUDGETS, fit_budget, validate_labels
from vectoclip.candidates import PROFILES, comparable_job, plan
from vectoclip.media import SECOND
from vectoclip.scoring import overlap
from vectoclip.storage import project

MIN_IOU = .30


def refinable(item, truth):
    # With unconstrained clipping inside this context, its intersection with
    # ground truth is the longest possible exact-contained proposal.
    available = min(item["context_end_s"], truth["end_s"]) - max(item["context_start_s"], truth["start_s"])
    return available + 1e-9 >= MIN_IOU * (truth["end_s"] - truth["start_s"])


def one_to_one(candidates, labels, matches):
    edges = [[index for index, item in enumerate(candidates) if matches(item, label)] for label in labels]
    ownership = {}

    def assign(label, visited):
        for candidate in edges[label]:
            if candidate in visited:
                continue
            visited.add(candidate)
            if candidate not in ownership or assign(ownership[candidate], visited):
                ownership[candidate] = label
                return True
        return False

    return sum(assign(label, set()) for label in range(len(labels)))


def ideal_durations(highlights, duration):
    ordered = sorted(highlights, key=lambda label: label["start_s"])
    if any(a["end_s"] > b["start_s"] for a, b in zip(ordered, ordered[1:])):
        return None
    lengths = sorted(MIN_IOU * (label["end_s"] - label["start_s"]) for label in ordered)
    required = list(accumulate(lengths))
    return {str(fraction): sum(total <= duration * fraction + 1e-9 for total in required)
            for fraction in BUDGETS}


def inspect(connection, report, labels, limits):
    windows = validate_labels(labels)
    job = comparable_job(connection, report)
    evaluated, _, duration = fit_budget(report["candidates"], windows, .10)
    reviewed, _, _ = fit_budget(report["candidates"], windows, 1.)
    original_rank = {candidate["id"]: index for index, candidate in enumerate(report["candidates"], 1)}
    selected = {c["id"] for c in evaluated}
    single = {c["id"] for c in reviewed if c["end_s"] - c["start_s"] <= duration * .10 + 1e-9}
    pools = {limit: plan(connection, report, replace(PROFILES["balanced"], candidates=limit))
             for limit in limits}
    events = []
    for truth in labels["highlights"]:
        low, high = (round(truth[name] * SECOND) for name in ("start_s", "end_s"))
        sample = connection.execute("SELECT 1 FROM frames WHERE job=? AND time>=? AND time<? LIMIT 1",
                                    (job["id"], low, high)).fetchone() is not None
        matching = [(original_rank[c["id"]], c) for c in reviewed
                    if overlap(c, truth) >= MIN_IOU]
        anchored = any(truth["start_s"] <= c["timestamp_s"] < truth["end_s"] for c in report["candidates"])
        final = [(i, c) for i, c in matching if c["id"] in selected]
        if final:
            cause = "matched" if any(c["category"] == truth["category"] for _, c in final) else "category"
        elif not sample:
            cause = "sample"
        elif not matching:
            cause = "boundary" if anchored else "generation"
        elif not any(c["id"] in single for _, c in matching):
            cause = "duration"
        else:
            cause = "ranking"
        events.append({
            "truth": truth, "failure": cause, "sampled": sample, "has_anchor": anchored,
            "first_matching_rank": matching[0][0] if matching else None,
            "any_correct_category": any(c["category"] == truth["category"] for _, c in matching),
            "fits_alone": any(c["id"] in single for _, c in matching),
            "pool": {str(n): {
                "proposal": any(overlap(c, truth) >= MIN_IOU for c in p["candidates"]),
                "context": any(refinable(c, truth) for c in p["candidates"]),
            } for n, p in pools.items()},
        })
    quiet = [label for label in labels["highlights"] if label["category"] == "emotional"]
    return {"source_sha256": report["source_sha256"], "events": events,
            "pool_sizes": {str(n): len(p["candidates"]) for n, p in pools.items()},
            "oracle_counts": {str(n): {
                "proposal": one_to_one(p["candidates"], labels["highlights"],
                                       lambda c, label: overlap(c, label) >= MIN_IOU),
                "context": one_to_one(p["candidates"], labels["highlights"], refinable),
            } for n, p in pools.items()},
            "ideal_nonoverlapping_clip_count": ideal_durations(labels["highlights"], duration),
            "ideal_quiet_clip_count": ideal_durations(quiet, duration)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("analysis", type=Path)
    parser.add_argument("annotations", type=Path)
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--limits", type=int, nargs="+", default=[8, 20, 48, 96])
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    with project(args.project, writable=False) as connection:
        result = inspect(connection, json.loads(args.analysis.read_text(encoding="utf-8")),
                         json.loads(args.annotations.read_text(encoding="utf-8")), args.limits)
    atomic_json(args.output, result)


if __name__ == "__main__":
    main()
