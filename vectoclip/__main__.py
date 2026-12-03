"""Windows research CLI. Run with python -m vectoclip."""
import argparse
from math import isfinite
import json
from pathlib import Path
import signal
import sqlite3
import sys

import av

from stage0 import snapshot
from .engine import analyze, rerank
from .media import SECOND
from .provider import ClipProvider
from .scoring import CATEGORIES, categories
from .storage import project, read_checkpoint, resolve

PRESETS = {"fast": (2., 0.8, 256), "balanced": (1., 0.35, 384), "high": (0.5, 0.2, 640)}


class Control:
    canceled = False

    def cancel(self, _signum, _frame):
        self.canceled = True

    def check(self):
        if self.canceled:
            raise KeyboardInterrupt

    @staticmethod
    def report(stage, current, total, **details):
        print(json.dumps({"stage": stage, "processed_s": current / SECOND,
                          "total_s": total / SECOND if total is not None else None, **details}),
              file=sys.stderr, flush=True)


def scoring_args(parser):
    parser.add_argument("--category", choices=["auto", "custom", *CATEGORIES], default="auto")
    parser.add_argument("--prompt", action="append", default=[])
    parser.add_argument("--negative", action="append", default=[])
    parser.add_argument("--weights", type=Path, help="JSON overrides keyed by category")
    parser.add_argument("--mode", choices=["visual", "temporal", "audio", "full"], default="full")
    parser.add_argument("--threshold", type=float)
    parser.add_argument("--top", type=int, default=20)
    parser.add_argument("--before", type=float, default=1.5)
    parser.add_argument("--after", type=float, default=2.)
    parser.add_argument("--output", type=Path, default=Path("runs/stage1.json"))
    parser.add_argument("--threads", type=int, default=6)


def parameters():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, default=Path("runs/project.sqlite3"))
    commands = parser.add_subparsers(dest="command", required=True)
    ingest = commands.add_parser("analyze", help="Analyze or resume a source and rank results")
    ingest.add_argument("video", type=Path)
    ingest.add_argument("--backend", choices=["cpu", "hip", "cuda"], default="cpu")
    ingest.add_argument("--precision", choices=["fp32", "fp16"], default="fp32")
    ingest.add_argument("--quality", choices=PRESETS, default="balanced")
    ingest.add_argument("--interval", type=float)
    ingest.add_argument("--minimum-interval", type=float)
    ingest.add_argument("--max-edge", type=int)
    ingest.add_argument("--batch", type=int, default=8)
    ingest.add_argument("--cut-threshold", type=float, default=0.22)
    ingest.add_argument("--video-stream", type=int)
    ingest.add_argument("--no-audio", action="store_true")
    scoring_args(ingest)
    search = commands.add_parser("rank", help="Rank a completed visual analysis without reopening the media")
    search.add_argument("job")
    scoring_args(search)
    status = commands.add_parser("status", help="List jobs or inspect a specific ID")
    status.add_argument("job", nargs="?")
    commands.add_parser("download-model", help="Download and verify the pinned CLIP model")
    return parser.parse_args()


def validated_config(args):
    interval, minimum, edge = PRESETS[args.quality]
    interval = args.interval if args.interval is not None else interval
    minimum = args.minimum_interval if args.minimum_interval is not None else min(minimum, interval)
    edge = args.max_edge if args.max_edge is not None else edge
    if not (0.10 <= minimum <= interval <= 30 and 128 <= edge <= 1024 and
            1 <= args.batch <= 32 and 0 < args.cut_threshold <= 1):
        raise ValueError("Invalid sampling intervals, analysis edge, cut threshold or batch size")
    if args.backend == "cpu" and args.precision == "fp16":
        raise ValueError("Use FP32 for CPU")
    return {"interval_us": round(interval * SECOND), "min_interval_us": round(minimum * SECOND),
            "max_edge": edge, "batch": args.batch, "cut_threshold": args.cut_threshold,
            "video_stream": args.video_stream}


def main():
    args = parameters()
    if args.command == "download-model":
        print(snapshot(True)[0])
        return
    if args.command == "status":
        with project(args.project, writable=False) as connection:
            if args.job:
                records = [dict(resolve(connection, args.job))]
                if records[0]["checkpoint"]:
                    checkpoint = read_checkpoint(records[0]["checkpoint"])
                    checkpoint.pop("thumb", None)
                    records[0]["checkpoint"] = checkpoint
            else:
                records = [dict(row) for row in connection.execute(
                    "SELECT id,path,state,error,video_done,audio_done,duration FROM jobs ORDER BY rowid DESC")]
            print(json.dumps(records, indent=2))
        return
    if not (1 <= args.threads <= 32 and 1 <= args.top <= 500 and
            isfinite(args.before) and 0 <= args.before <= 30 and
            isfinite(args.after) and 0.1 <= args.after <= 30):
        raise ValueError("Invalid ranking window, top count or thread count")
    path = args.project.resolve()
    blocked_paths = [Path(str(path) + suffix) for suffix in ("", "-wal", "-shm", ".lock", "-journal")]
    if args.command == "analyze":
        if args.video.resolve() in blocked_paths:
            raise ValueError("Source video must differ from the project database and sidecars")
        blocked_paths.append(args.video.resolve())
    if args.output.resolve() in blocked_paths:
        raise ValueError("Output path overlaps the project or video")
    overrides = json.loads(args.weights.read_text(encoding="utf-8")) if args.weights else None
    selected = categories(args.category, args.prompt, args.negative, overrides, args.threshold)
    ranking = selected, args.mode, args.top, args.before, args.after
    control = Control()
    signal.signal(signal.SIGINT, control.cancel)
    if hasattr(signal, "SIGBREAK"):
        signal.signal(signal.SIGBREAK, control.cancel)
    try:
        with project(args.project) as connection:
            if args.command == "analyze":
                provider = ClipProvider(args.backend, args.precision, args.threads)
                result = analyze(connection, args.video, validated_config(args), provider,
                                 not args.no_audio, ranking, args.output, control.check, control.report)
            else:
                result = rerank(connection, args.job, lambda meta: ClipProvider(
                    meta["backend"], meta["precision"], args.threads),
                    ranking, args.output, control.check, control.report)
    finally:
        signal.signal(signal.SIGINT, signal.default_int_handler)
        if hasattr(signal, "SIGBREAK"):
            signal.signal(signal.SIGBREAK, signal.SIG_DFL)
    print(json.dumps({"job_id": result["job_id"], "candidates": len(result["candidates"]),
                      "partial": result["media"]["partial"], "output": str(args.output)}))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("Canceled. Committed checkpoints are retained.", file=sys.stderr)
        raise SystemExit(130)
    except (ValueError, RuntimeError, OSError, sqlite3.Error, av.FFmpegError) as error:
        print(f"Analysis failed: {error}", file=sys.stderr)
        raise SystemExit(1)
