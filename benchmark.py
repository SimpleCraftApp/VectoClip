"""Compare isolated CPU and requested GPU runs, with failure records."""
import argparse
import json
import subprocess
import sys
from pathlib import Path
from time import perf_counter

from stage0 import atomic_json


def metrics(candidates, annotations, limit=5, minimum_iou=0.3):
    remaining = list(annotations)
    hits = 0
    precision_sum = 0.0
    for rank, candidate in enumerate(candidates[:limit], 1):
        best_iou, best_index = 0.0, None
        for index, label in enumerate(remaining):
            intersection = min(candidate["end_s"], label["end_s"]) - max(
                candidate["start_s"], label["start_s"])
            union = max(candidate["end_s"], label["end_s"]) - min(
                candidate["start_s"], label["start_s"])
            iou = max(0, intersection) / union
            if iou > best_iou:
                best_iou, best_index = iou, index
        if best_iou >= minimum_iou:
            remaining.pop(best_index)
            hits += 1
            precision_sum += hits / rank
    return {"limit": limit, "minimum_iou": minimum_iou,
            "recall": hits / len(annotations) if annotations else None,
            "average_precision_at_k": precision_sum / len(annotations) if annotations else None,
            "missed": remaining}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("annotations", type=Path)
    parser.add_argument("--gpu", choices=["hip", "cuda"], default="hip")
    parser.add_argument("--output-dir", type=Path, default=Path("runs/benchmark"))
    parser.add_argument("--timeout", type=float, default=900)
    args = parser.parse_args()
    labels = json.loads(args.annotations.read_text(encoding="utf-8"))
    results = []
    for backend, precision in [("cpu", "fp32"), (args.gpu, "fp32"), (args.gpu, "fp16")]:
        output = args.output_dir / f"{backend}-{precision}.json"
        cmd = [sys.executable, str(Path(__file__).with_name("stage0.py")), str(args.video),
               "--backend", backend, "--precision", precision, "--repeat", "2",
               "--output", str(output)]
        start = perf_counter()
        record = {"backend": backend, "precision": precision}
        try:
            completed = subprocess.run(cmd, capture_output=True, text=True,
                                       timeout=args.timeout, errors="replace")
        except subprocess.TimeoutExpired:
            record["status"] = "timeout"
        else:
            record.update(exit_code=completed.returncode, stderr=completed.stderr[-5000:])
            if completed.returncode == 0:
                data = json.loads(output.read_text(encoding="utf-8"))
                for run in data["runs"]:
                    run["quality"] = metrics(run["candidates"], labels)
                record.update(status="measured", data=data)
            else:
                record["status"] = "failed"
        record["process_wall_s"] = perf_counter() - start
        results.append(record)
        atomic_json(args.output_dir / "summary.json", results)
    if results[0]["status"] != "measured":
        raise SystemExit("CPU baseline failed. See the benchmark summary.")


if __name__ == "__main__":
    main()
