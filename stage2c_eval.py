"""Reproduce independent Stage 2C ablations, coverage ceilings and editorial measurements."""
import argparse
import json
from pathlib import Path
from time import perf_counter
from uuid import uuid4

from stage0 import atomic_json, digest, peak_ram
from stage1_benchmark import evaluate
from stage2a_eval import BUDGETS, evaluate_budget, fit_budget, validate_labels
from stage2b_diagnostics import MIN_IOU, ideal_durations, one_to_one
from stage2b_eval import VALIDATION, catalog, checked_run, summarize
from stage2b1_eval import optimized_scores
from vectoclip.discovery import Discovery, MODES, discover, prepare
from vectoclip.refinement import Boundaries
from vectoclip.scoring import overlap
from vectoclip.storage import project


EXPOSURE_PAIRS = (("clip-temporal", "multimodal"), ("temporal", "audio-score"), ("temporal", "multimodal"),
                  ("clip-temporal", "uniform"), ("clip-temporal", "scene"), ("multimodal", "refined"))


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def close_exposure(first, second, labels, fraction):
    """Match selected duration without adapting the clip boundaries or seeing scored labels."""
    windows = validate_labels(labels)
    guesses = [fraction * (.60 + .40 * i / 16) for i in range(17)]
    left = [fit_budget(first, windows, value)[:2] for value in guesses]
    right = [fit_budget(second, windows, value)[:2] for value in guesses]
    pairs = [(a, b) for a in left for b in right if min(a[1], b[1]) > 0 and abs(a[1] - b[1]) <= .25]
    if not pairs:
        return None
    a, b = max(pairs, key=lambda pair: (min(pair[0][1], pair[1][1]), -abs(pair[0][1]-pair[1][1])))
    return [{**evaluate(picks, labels), "used_seconds": used} for picks, used in (a, b)]


def editorial(candidates, labels, budget):
    annotated = [label for label in labels["highlights"] if "editorial_start_s" in label]
    remaining = list(annotated)
    rows = []
    for clip in fit_budget(candidates, labels["windows"], budget)[0]:
        event = max(remaining, key=lambda label: overlap(clip, label), default=None)
        if event is None or overlap(clip, event) < MIN_IOU:
            continue
        remaining.remove(event)
        editorial_span = {"start_s": event["editorial_start_s"], "end_s": event["editorial_end_s"]}
        rows.append({"event_retained": clip["start_s"] <= event["start_s"] and clip["end_s"] >= event["end_s"],
                     "editorial_iou": overlap(clip, editorial_span),
                     "start_error_s": abs(clip["start_s"] - editorial_span["start_s"]),
                     "end_error_s": abs(clip["end_s"] - editorial_span["end_s"])})
    return rows


def fixed_boundary_pairs(original, refined, labels):
    """Compare an original proposal and its exact-ID refinement, independent of selection."""
    revised = {item["id"]: item for item in refined}
    pairs = []
    for event in labels["highlights"]:
        if "editorial_start_s" not in event:
            continue
        eligible = [clip for clip in original if clip["id"] in revised and overlap(clip, event) >= MIN_IOU]
        if not eligible:
            continue
        before = max(eligible, key=lambda clip: overlap(clip, event))
        desired = {"start_s": event["editorial_start_s"], "end_s": event["editorial_end_s"]}
        def measure(clip):
            return {"iou": overlap(clip, desired), "seconds": clip["end_s"] - clip["start_s"],
                    "covers_event": clip["start_s"] <= event["start_s"] and clip["end_s"] >= event["end_s"]}
        pairs.append({"event": event["note"], "original": measure(before), "refined": measure(revised[before["id"]])})
    return pairs


def benchmark(args, entry, folder, db):
    source = args.media / entry["file"]
    if not source.is_file() or digest(source) != entry["sha256"]:
        raise ValueError(f"Missing source or wrong digest for {source}")
    annotation = read(VALIDATION / entry["annotations"])
    windows = validate_labels(annotation)
    total = sum(w["end_s"] - w["start_s"] for w in windows)
    report, timing = checked_run(folder, "visual-and-audio", ["--project", str(db), "analyze", str(source),
                                 "--backend", args.backend, "--precision", "fp16" if args.backend == "hip" else "fp32",
                                 "--retrieval", "context", "--mode", "temporal", "--top", "500", "--collect-audio"], args.timeout)
    if report is None or report["source_sha256"] != entry["sha256"]:
        raise RuntimeError(f"Analysis did not produce a matching report. See {folder}")
    row = {"title": entry["title"], "file": entry["file"], "split": entry["split"], "audio": report["audio"],
           "visual_worker": dict(timing, run=report["run"], peaks=report.get("video_execution"),
                                 peak_ram_bytes=report["peak_process_ram_bytes"]),
           "duration_ceiling": ideal_durations(annotation["highlights"], total),
           "quiet_ceiling": ideal_durations([t for t in annotation["highlights"] if t["category"] == "emotional"], total),
           "pool": {}, "results": {}, "same_duration": {}, "editorial": {}}
    ranks = {}
    started = perf_counter()
    with project(db, writable=False) as connection:
        for mode in MODES:
            ranks[mode], job, _ = discover(connection, report, Discovery(mode=mode), lambda: None)
        assert {c["id"] for c in ranks["temporal"]} == {c["id"] for c in ranks["audio-score"]}
        ranks["refined"] = prepare(ranks["multimodal"], connection, job, Boundaries(), audio=True, check=lambda: None)
    row["editorial_worker_s"] = perf_counter() - started
    row["editorial_process_peak_ram_bytes"] = peak_ram()
    for name, candidates in ranks.items():
        scoped = fit_budget(candidates, windows, 1.)[0]
        row["pool"][name] = {"candidates": len(candidates), "eligible": len(scoped),
                             "oracle": one_to_one(scoped, annotation["highlights"], lambda c, t: overlap(c, t) >= MIN_IOU)}
        row["results"][name] = [evaluate_budget(candidates, annotation, value) for value in BUDGETS]
    for mode in ("clip-temporal", "multimodal", "refined"):
        row["results"][mode + "-diverse"] = optimized_scores(ranks[mode], annotation)
    for a, b in EXPOSURE_PAIRS:
        row["same_duration"][f"{a}/{b}"] = [close_exposure(ranks[a], ranks[b], annotation, value) for value in BUDGETS]
    for mode in ("multimodal", "refined"):
        row["editorial"][mode] = [editorial(ranks[mode], annotation, value) for value in BUDGETS]
    row["boundary_pairs"] = fixed_boundary_pairs(ranks["multimodal"], ranks["refined"], annotation)
    atomic_json(folder / "rankings.json", ranks)
    return row


def run(args):
    catalog2b1 = read(VALIDATION / "stage2b1.json")
    old = [dict(x, split="stage2a" if x["split"] == "regression" else "stage2b") for x in catalog("all")]
    old += [dict(x, split="stage2b1") for x in catalog2b1]
    fresh = read(VALIDATION / "stage2c.json")
    if len({x["sha256"] for x in [*old, *fresh]}) != len([*old, *fresh]):
        raise ValueError("Each source must belong to one evaluation split")
    titles = (old if args.split == "regression" else fresh if args.split == "new" else [*old, *fresh])
    titles = [item for item in titles if not args.source or Path(item["file"]).stem in args.source]
    if not titles:
        raise ValueError("No matching titles")
    run_dir = args.output_dir / f"run-{uuid4().hex[:10]}"
    run_dir.mkdir(parents=True)
    print(run_dir, flush=True)
    rows = []
    for item in titles:
        folder = run_dir / Path(item["file"]).stem
        folder.mkdir()
        db = getattr(args, item["split"] + "_project")
        rows.append(benchmark(args, item, folder, db))
        atomic_json(run_dir / "summary.json", rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    inspect = commands.add_parser("summarize")
    inspect.add_argument("summary", type=Path)
    bench = commands.add_parser("run")
    bench.add_argument("--split", choices=["all", "new", "regression"], default="all")
    bench.add_argument("--source", action="append")
    bench.add_argument("--backend", choices=["hip", "cpu"], default="hip")
    bench.add_argument("--timeout", type=float, default=900.)
    for flag, path in (("media", "runs/corpus"), ("output-dir", "runs/stage2c-eval"),
                       ("stage2a-project", "runs/stage2a-corpus.sqlite3"), ("stage2b-project", "runs/stage2b-visual.sqlite3"),
                       ("stage2b1-project", "runs/stage2b1-visual.sqlite3"), ("new-project", "runs/stage2c-project.sqlite3")):
        bench.add_argument("--" + flag, type=Path, default=Path(path))
    args = parser.parse_args()
    if args.command == "summarize":
        print(json.dumps(summarize(read(args.summary)), indent=2))
    else:
        run(args)


if __name__ == "__main__":
    main()
