"""Evaluate Stage 1 and Stage 2A with source-title splits and fixed time budgets."""
import argparse
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
import struct
from uuid import uuid4

import av
from PIL import Image, ImageDraw

from stage0 import atomic_json, digest
from stage1_benchmark import evaluate, worker
from vectoclip.media import SECOND, timestamp
from vectoclip.retrieval import union_duration
from vectoclip.scoring import CATEGORIES, overlap

BUDGETS = (.05, .10, .20)
ROOT = Path(__file__).resolve().parent


def validate_labels(data):
    windows = sorted(data["windows"], key=lambda item: item["start_s"])
    end = 0.
    for window in windows:
        if not end <= window["start_s"] < window["end_s"] < float("inf"):
            raise ValueError("Reviewed windows must be ordered, positive-length and disjoint")
        end = window["end_s"]
    if not windows:
        raise ValueError("At least one reviewed window is required")
    for item in data["highlights"]:
        if item["category"] not in CATEGORIES or not any(
                w["start_s"] <= item["start_s"] < item["end_s"] <= w["end_s"] for w in windows):
            raise ValueError("Each highlight needs a valid category and a containing reviewed window")
    return windows


def fit_budget(candidates, windows, fraction):
    duration = sum(w["end_s"] - w["start_s"] for w in windows)
    accepted, intervals = [], []
    for candidate in candidates:
        window = next((w for w in windows
                       if w["start_s"] <= candidate["timestamp_s"] < w["end_s"]), None)
        if window is None:
            continue
        begin = max(window["start_s"], candidate["start_s"])
        end = min(window["end_s"], candidate["end_s"])
        if end <= begin:
            continue
        if union_duration([*intervals, (begin, end)]) <= duration * fraction + 1e-9:
            intervals.append((begin, end))
            accepted.append(dict(candidate, start_s=begin, end_s=end))
    return accepted, union_duration(intervals), duration


def evaluate_budget(candidates, labels, fraction):
    windows = validate_labels(labels)
    accepted, used, duration = fit_budget(candidates, windows, fraction)
    result = evaluate(accepted, labels)
    groups = {}
    for name in CATEGORIES:
        category_labels = dict(labels, highlights=[x for x in labels["highlights"] if x["category"] == name])
        category_candidates = [x for x in accepted if x["category"] == name]
        if result["positives"] or category_candidates:
            groups[name] = evaluate(category_candidates, category_labels)
    emotion = [x for x in labels["highlights"] if x["category"] == "emotional"]
    anchor_hits = sum(any(label["start_s"] <= c["timestamp_s"] < label["end_s"] for c in accepted)
                      for label in labels["highlights"])
    result.update(budget_fraction=fraction, used_seconds=used, evaluated_seconds=duration,
                  categories=groups, quiet_positives=len(emotion),
                  anchor_hits=anchor_hits,
                  quiet_hits=len(emotion) - sum(x["category"] == "emotional" for x in result["missed"]))
    return result


def sample_hash(project, job):
    result = hashlib.sha256()
    with closing(sqlite3.connect(project)) as connection:
        for time, pts, base in connection.execute(
                "SELECT time,pts,time_base FROM frames WHERE job=? ORDER BY time", (job,)):
            result.update(struct.pack("<qq", time, pts))
            result.update(base.encode() + b"\0")
    return result.hexdigest()


def inspect(media, start, end, step, output):
    if not 0 <= start < end or not .1 <= step <= 300 or (end - start) / step > 100:
        raise ValueError("Provide a positive review window with at most 100 sampled frames")
    times = []
    time = start
    while time < end and len(times) < 100:
        times.append(time)
        time = start + len(times) * step
    width, height = 192, 124
    sheet = Image.new("RGB", (width * 5, height * ((len(times) + 4) // 5)), "black")
    draw = ImageDraw.Draw(sheet)
    with av.open(str(media)) as container:
        stream = container.streams.video[0]
        first = next((value for f in container.decode(stream) if (value := timestamp(f)) is not None), None)
        if first is None:
            raise ValueError("Video has no presentation timestamps")
        for i, time in enumerate(times):
            ticks = int((time + first / SECOND) / float(stream.time_base))
            container.seek(ticks, stream=stream, backward=True)
            for frame in container.decode(stream):
                source_time = timestamp(frame)
                if source_time is None or source_time < first + round(time * SECOND):
                    continue
                x, y = i % 5 * width, i // 5 * height
                scale = min((width - 4) / frame.width, (height - 16) / frame.height)
                image = frame.reformat(width=max(1, round(frame.width * scale)),
                                       height=max(1, round(frame.height * scale)), format="rgb24").to_image()
                sheet.paste(image, (x + (width - image.width) // 2, y))
                draw.text((x + 4, y + height - 15), f"{(source_time - first) / SECOND:.3f} s", fill="white")
                break
    output.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(output)


def run(args):
    catalog = json.loads(args.manifest.read_text(encoding="utf-8"))
    if any(len({row[field] for row in catalog}) != len(catalog)
           for field in ("title", "file", "sha256")):
        raise ValueError("Use each source title and media digest only once across all splits")
    split = [row for row in catalog if row["split"] in args.split or "all" in args.split]
    if args.source:
        split = [row for row in split if Path(row["file"]).stem in args.source]
    if not split:
        raise ValueError("No matching source titles")
    output = args.output_dir / f"run-{uuid4().hex[:12]}"
    output.mkdir(parents=True)
    print(output, flush=True)
    project = args.project or (output / "analysis.sqlite3")
    connection_args = ["--project", str(project)]
    records = []
    rejected = False
    for title in split:
        source = args.media_dir / title["file"]
        labels = json.loads((args.manifest.parent / title["annotations"]).read_text(encoding="utf-8"))
        validate_labels(labels)
        source_output = output / source.stem
        source_output.mkdir()
        record = {"title": title["title"], "split": title["split"], "file": title["file"], "models": {}}
        records.append(record)
        if not source.is_file() or digest(source) != title["sha256"]:
            record["status"] = "source_missing_or_changed"
            rejected = True
            atomic_json(output / "summary.json", records)
            continue
        sample_digests = set()
        for model in args.model:
            model_output = source_output / model
            model_output.mkdir()
            flags = ["--model", model, "--backend", args.backend, "--precision", args.precision,
                     "--quality", args.quality, "--batch", str(args.batch), "--sampling-policy", args.sampling_policy]
            if args.interval is not None:
                flags += ["--interval", str(args.interval)]
            search_flags = ["--mode", "temporal", "--top", str(args.top)]
            command = [*connection_args, "analyze", str(source), *flags, *search_flags]
            cold, data = worker(model_output, "context", command, args.timeout)
            result = {"context": cold}
            record["models"][model] = result
            if data is None:
                rejected = True
                continue
            mark = sample_hash(project, data["job_id"])
            result["sample_sha256"] = mark
            sample_digests.add(mark)
            cold["legacy_protocol"] = evaluate(data["candidates"][:50], labels)
            cold["budgets"] = [evaluate_budget(data["candidates"], labels, fraction) for fraction in BUDGETS]
            if args.warm:
                result["warm"], warm = worker(model_output, "warm", command, args.timeout)
                result["identical_warm_candidates"] = bool(warm and data["candidates"] == warm["candidates"])
                rejected |= not result["identical_warm_candidates"]
            rank = [*connection_args, "rank", data["job_id"], *search_flags]
            if model == "clip":
                baseline, previous = worker(model_output, "stage1",
                                            [*rank, "--retrieval", "stage1"], args.timeout)
                result["stage1"] = baseline
                if previous is None:
                    rejected = True
                else:
                    baseline["legacy_protocol"] = evaluate(previous["candidates"][:50], labels)
                    baseline["budgets"] = [evaluate_budget(previous["candidates"], labels, fraction)
                                           for fraction in BUDGETS]
            if args.compare_visual:
                for version in (("context", "stage1") if model == "clip" else ("context",)):
                    extra, frame_only = worker(model_output, version + "-visual",
                                               [*rank, "--retrieval", version, "--mode", "visual"], args.timeout)
                    result[version + "_visual"] = extra
                    if frame_only is None:
                        rejected = True
                    else:
                        extra["budgets"] = [evaluate_budget(frame_only["candidates"], labels, fraction)
                                           for fraction in BUDGETS]
            if args.custom and "custom" in title:
                custom = title["custom"]
                query = [*rank, "--category", "custom", "--prompt", custom["prompt"],
                         "--threshold", "0.0", "--negative", custom["negative"]]
                run_custom, custom_data = worker(model_output, "custom", query, args.timeout)
                result["custom"] = run_custom
                if custom_data is None:
                    rejected = True
                else:
                    targets = [x for x in labels["highlights"] if x["category"] == custom["target_category"]
                               and ("target_start_s" not in custom or x["start_s"] in custom["target_start_s"])]
                    if not targets:
                        raise ValueError("The custom query has no matching annotation")
                    run_custom["query"] = custom["prompt"]
                    run_custom["top5"] = evaluate(custom_data["candidates"][:5], dict(labels, highlights=targets))
        record["same_sampled_frames"] = len(sample_digests) == 1 if len(args.model) > 1 else None
        if record["same_sampled_frames"] is False:
            rejected = True
        atomic_json(output / "summary.json", records)
    if rejected:
        raise SystemExit("One or more source/model comparisons failed. See the summary and worker logs.")


def pooled_metrics(rows, minutes):
    hits = sum(item["hits"] for item in rows)
    positives = sum(item["positives"] for item in rows)
    candidates = sum(item["evaluated_candidates"] for item in rows)
    ap = [item["ap"] for item in rows if item["ap"] is not None]
    errors = {}
    for field in ("mean_iou", "mean_start_error_s", "mean_end_error_s"):
        errors[field] = (sum((item[field] or 0.) * item["hits"] for item in rows) / hits
                         if hits else None)
    return {"hits": hits, "positives": positives, "evaluated_candidates": candidates,
            "recall": hits / positives if positives else None,
            "precision": hits / candidates if candidates else None,
            "mean_ap": sum(ap) / len(ap) if ap else None, "false_positives": candidates - hits,
            "false_positives_per_minute": (candidates - hits) / minutes if minutes else None, **errors}


def summarize(records, selected_split):
    groups = {}
    for item in records:
        if selected_split and item["split"] != selected_split:
            continue
        for model, variants in item["models"].items():
            for variant in ("stage1", "context", "stage1_visual", "context_visual"):
                for budget in variants.get(variant, {}).get("budgets", ()):
                    groups.setdefault((model, variant, budget["budget_fraction"]), []).append(budget)
    result = []
    for (model, variant, budget), rows in sorted(groups.items()):
        minutes = sum(row["evaluated_seconds"] for row in rows) / 60
        result.append({
            "model": model, "retrieval": variant, "budget": budget, "titles": len(rows),
            "used_seconds": sum(row["used_seconds"] for row in rows),
            "quiet_hits": sum(row["quiet_hits"] for row in rows),
            "quiet_positives": sum(row["quiet_positives"] for row in rows),
            **pooled_metrics(rows, minutes),
            "categories": {
                name: pooled_metrics([row["categories"][name] for row in rows if name in row["categories"]],
                                     minutes) for name in CATEGORIES
            },
        })
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    app = parser.add_subparsers(dest="command", required=True)
    review = app.add_parser("inspect", help="Build a timestamped contact sheet for manual annotations")
    review.add_argument("media", type=Path)
    review.add_argument("--start", type=float, default=0.)
    review.add_argument("--end", type=float, required=True)
    review.add_argument("--step", type=float, default=2.)
    review.add_argument("--output", type=Path, required=True)
    report = app.add_parser("summarize", help="Pool budget metrics per encoder and retrieval variant")
    report.add_argument("summary", type=Path)
    report.add_argument("--split", choices=["development", "calibration", "heldout"])
    bench = app.add_parser("run", help="Run model comparisons against frozen annotations")
    bench.add_argument("--manifest", type=Path, default=ROOT / "validation" / "stage2a.json")
    bench.add_argument("--media-dir", type=Path, default=Path("runs/corpus"))
    bench.add_argument("--output-dir", type=Path, default=Path("runs/stage2a-eval"))
    bench.add_argument("--project", type=Path)
    bench.add_argument("--split", choices=["all", "development", "calibration", "heldout"],
                       action="append")
    bench.add_argument("--source", action="append", help="Select a filename stem")
    bench.add_argument("--model", choices=["clip", "siglip2"], action="append")
    bench.add_argument("--backend", choices=["cpu", "hip"], default="hip")
    bench.add_argument("--precision", choices=["fp32", "fp16"], default="fp16")
    bench.add_argument("--quality", choices=["fast", "balanced", "high"], default="balanced")
    bench.add_argument("--interval", type=float, help="Override nominal sampling interval in seconds")
    bench.add_argument("--sampling-policy", choices=["stage1", "ambiguity"], default="stage1")
    bench.add_argument("--batch", type=int, default=8)
    bench.add_argument("--top", type=int, default=500)
    bench.add_argument("--timeout", type=float, default=900.)
    bench.add_argument("--warm", action="store_true")
    bench.add_argument("--custom", action="store_true")
    bench.add_argument("--compare-visual", action="store_true",
                       help="Rerank both retrieval versions without any temporal or audio contribution")
    args = parser.parse_args()
    if args.command == "inspect":
        inspect(args.media, args.start, args.end, args.step, args.output)
    elif args.command == "summarize":
        records = json.loads(args.summary.read_text(encoding="utf-8"))
        print(json.dumps(summarize(records, args.split), indent=2))
    else:
        args.split = args.split or ["all"]
        args.model = list(dict.fromkeys(args.model or ["clip", "siglip2"]))
        run(args)


if __name__ == "__main__":
    main()
