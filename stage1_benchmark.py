"""Benchmark fresh and cached analysis, ablations and crash recovery."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
from time import perf_counter
from uuid import uuid4

from stage0 import atomic_json
from vectoclip.scoring import overlap

PROFILES = {
    "balanced": ["--interval", "1", "--batch", "8", "--max-edge", "384"],
    "small-batch": ["--interval", "1", "--batch", "2", "--max-edge", "384"],
    "dense": ["--interval", "0.5", "--batch", "8", "--max-edge", "384"],
    "smaller-image": ["--interval", "1", "--batch", "8", "--max-edge", "224"],
    "long": ["--quality", "fast", "--interval", "2", "--batch", "16"],
}
DEVICES = {"cpu": ("cpu", "fp32"), "hip32": ("hip", "fp32"), "hip16": ("hip", "fp16")}


def evaluate(candidates, labels, iou=0.30):
    """Score timestamp matches only; category agreement is a separate metric."""
    windows = labels.get("windows")
    positives = labels["highlights"]
    eligible = [c for c in candidates if windows is None or any(
        w["start_s"] <= c["timestamp_s"] < w["end_s"] for w in windows)]
    end_errors = []
    start_errors = []
    hits, category_hits, precision_sum, ious = 0, 0, 0., []
    remaining = list(positives)
    for rank, candidate in enumerate(eligible, 1):
        match = max(remaining, key=lambda label: overlap(candidate, label), default=None)
        if match is None or (value := overlap(candidate, match)) < iou:
            continue
        remaining.remove(match)
        hits += 1
        category_hits += candidate["category"] == match["category"]
        precision_sum += hits / rank
        ious.append(value)
        start_errors.append(abs(candidate["start_s"] - match["start_s"]))
        end_errors.append(abs(candidate["end_s"] - match["end_s"]))
    minutes = sum(w["end_s"] - w["start_s"] for w in windows) / 60 if windows else None
    return {"hits": hits, "positives": len(positives), "evaluated_candidates": len(eligible),
            "category_matches": category_hits, "false_positives": len(eligible) - hits,
            "recall": hits / len(positives) if positives else None,
            "precision": hits / len(eligible) if eligible else None,
            "ap": precision_sum / len(positives) if positives else None,
            "mean_iou": sum(ious) / hits if hits else None,
            "mean_start_error_s": sum(start_errors) / hits if hits else None,
            "mean_end_error_s": sum(end_errors) / hits if hits else None,
            "negative_windows": sum(not any(p["start_s"] < w["end_s"] and p["end_s"] > w["start_s"]
                                             for p in positives) for w in windows) if windows else None,
            "false_positives_per_minute": (len(eligible) - hits) / minutes if minutes else None,
            "minimum_iou": iou, "missed": remaining}


def worker(root, name, command, timeout, kill_after=None):
    output, log = root / f"{name}.json", root / f"{name}.log"
    args = [sys.executable, "-m", "vectoclip", *command, "--output", str(output)]
    start = perf_counter()
    failure = None
    cut_samples = 0
    with log.open("wb", buffering=0) as stderr:
        process = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=stderr)
        try:
            if kill_after is None:
                process.wait(timeout=timeout)
            else:
                with log.open(encoding="utf-8", errors="replace") as events:
                    while process.poll() is None and perf_counter() - start < timeout:
                        for line in events:
                            try:
                                event = json.loads(line)
                            except ValueError:
                                continue
                            if event.get("stage") == "video" and event["samples"] >= kill_after:
                                cut_samples = event["samples"]
                                break
                        if cut_samples:
                            failure = "killed_after_checkpoint"
                            break
                        try:
                            process.wait(timeout=.05)
                        except subprocess.TimeoutExpired:
                            continue
                if not cut_samples:
                    failure = "checkpoint_not_observed"
        except subprocess.TimeoutExpired:
            failure = "timeout"
        finally:
            if process.poll() is None:
                process.kill()
            process.wait()
    elapsed = perf_counter() - start
    status = failure or ("measured" if process.returncode == 0 else "failed")
    report = {"status": status, "exit_code": process.returncode, "wall_s": elapsed, "log": str(log)}
    if cut_samples:
        report["observed_committed_samples"] = cut_samples
    if status != "measured":
        return report, None
    data = json.loads(output.read_text(encoding="utf-8"))
    report.update(result=str(output), samples=data["samples"], run=data["run"],
                  execution=data["current_execution"], video_execution=data["video_execution"],
                  media=data["media"], audio=data["audio"], timings=data["checkpoint_metrics"],
                  peak_ram_bytes=data["peak_process_ram_bytes"], candidates=len(data["candidates"]),
                  wall_s_per_video_minute=elapsed * 60 / data["media"]["duration_s"])
    return report, data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("--output-dir", type=Path, default=Path("runs/stage1-benchmark"))
    parser.add_argument("--device", action="append", choices=DEVICES)
    parser.add_argument("--profile", action="append", choices=PROFILES)
    parser.add_argument("--retrieval", choices=["stage1", "context"], default="stage1")
    parser.add_argument("--mode", choices=["visual", "temporal", "audio", "full"], default="full")
    parser.add_argument("--annotations", type=Path)
    parser.add_argument("--ablations", action="store_true")
    parser.add_argument("--recover-after", type=int)
    parser.add_argument("--top", type=int, default=20)
    parser.add_argument("--threshold", type=float, default=.025)
    parser.add_argument("--timeout", type=float, default=900.)
    args = parser.parse_args()
    labels = json.loads(args.annotations.read_text(encoding="utf-8")) if args.annotations else None
    args.output_dir.mkdir(parents=True, exist_ok=True)
    root = args.output_dir / f"run-{uuid4().hex[:12]}"
    root.mkdir()
    records = []
    print(root, flush=True)
    common = ["--top", str(args.top), "--threshold", str(args.threshold)]
    for device in args.device or list(DEVICES):
        for profile in args.profile or ["balanced"]:
            folder = root / f"{device}-{profile}"
            folder.mkdir()
            project = ["--project", str(folder / "analysis.sqlite3")]
            backend, precision = DEVICES[device]
            launch = ["analyze", str(args.video), "--retrieval", args.retrieval, "--mode", args.mode,
                      "--backend", backend,
                      "--precision", precision, *PROFILES[profile], *common]
            entry = {"device": device, "profile": profile}
            entry["cold"], data = worker(folder, "cold", project + launch, args.timeout)
            if data is not None:
                entry["warm"], _ = worker(folder, "warm", project + launch, args.timeout)
                if args.ablations:
                    entry["ablations"] = {}
                    for mode in ("visual", "temporal", "audio", "full"):
                        cmd = project + ["rank", data["job_id"], "--retrieval", args.retrieval,
                                         "--mode", mode, *common]
                        measured, result = worker(folder, mode, cmd, args.timeout)
                        if labels and result is not None:
                            measured["accuracy"] = evaluate(result["candidates"], labels)
                        entry["ablations"][mode] = measured
                if labels:
                    entry["cold"]["accuracy"] = evaluate(data["candidates"], labels)
                if args.recover_after:
                    recovery = ["--project", str(folder / "interrupted.sqlite3"), *launch]
                    entry["interruption"], _ = worker(folder, "interrupted", recovery, args.timeout,
                                                       kill_after=args.recover_after)
                    entry["resumed"], resumed = worker(folder, "resumed", recovery, args.timeout)
                    if resumed is not None:
                        entry["resumed"]["same_candidates_as_clean"] = (
                            data["candidates"] == resumed["candidates"])
                        entry["resumed"]["same_sample_count_as_clean"] = data["samples"] == resumed["samples"]
            records.append(entry)
            atomic_json(root / "summary.json", records)
    if any(record["cold"]["status"] != "measured" or record["warm"]["status"] != "measured"
           or any(mode["status"] != "measured" for mode in record.get("ablations", {}).values())
           or ("resumed" in record and (
               record["interruption"]["status"] != "killed_after_checkpoint" or
               record["resumed"]["status"] != "measured" or
               not record["resumed"]["run"]["resumed"] or
               not record["resumed"]["same_candidates_as_clean"] or
               not record["resumed"]["same_sample_count_as_clean"]))
           for record in records):
        raise SystemExit("At least one requested benchmark failed. See the summary and worker logs.")


if __name__ == "__main__":
    main()
