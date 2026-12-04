"""Windows research CLI. Run with python -m vectoclip."""
import argparse
from math import isfinite
import json
from pathlib import Path
import signal
import sqlite3
import sys

import av

from .engine import analyze, rerank
from . import context_cli, editorial_cli, media_cli
from .handoff import extract
from .media import SECOND
from .provider import ClipProvider, MODELS, model_snapshot, restore_provider
from .retrieval import Policy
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
    parser.add_argument("--mode", choices=["visual", "temporal", "audio", "full"], default="temporal")
    parser.add_argument("--retrieval", choices=["stage1", "context"], default="context")
    parser.add_argument("--budget-percent", type=float, default=100.)
    parser.add_argument("--quiet-share", type=float, default=.20)
    parser.add_argument("--threshold", type=float)
    parser.add_argument("--top", type=int, default=20)
    parser.add_argument("--before", type=float, default=1.5)
    parser.add_argument("--after", type=float, default=2.)
    parser.add_argument("--output", type=Path, default=Path("runs/stage1.json"))
    parser.add_argument("--threads", type=int, default=6)


def parameters():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path)
    commands = parser.add_subparsers(dest="command", required=True)
    ingest = commands.add_parser("analyze", help="Analyze or resume a source and rank results")
    ingest.add_argument("video", type=Path)
    ingest.add_argument("--model", choices=MODELS, default="clip")
    ingest.add_argument("--backend", choices=["cpu", "hip", "cuda"], default="cpu")
    ingest.add_argument("--precision", choices=["fp32", "fp16"], default="fp32")
    ingest.add_argument("--quality", choices=PRESETS, default="balanced")
    ingest.add_argument("--interval", type=float)
    ingest.add_argument("--minimum-interval", type=float)
    ingest.add_argument("--sampling-policy", choices=["stage1", "ambiguity"], default="stage1")
    ingest.add_argument("--max-edge", type=int)
    ingest.add_argument("--batch", type=int, default=8)
    ingest.add_argument("--cut-threshold", type=float, default=0.22)
    ingest.add_argument("--video-stream", type=int)
    audio = ingest.add_mutually_exclusive_group()
    audio.add_argument("--no-audio", action="store_true")
    audio.add_argument("--collect-audio", action="store_true", help="Cache acoustic features independently of ranking")
    scoring_args(ingest)
    search = commands.add_parser("rank", help="Rank a completed visual analysis without reopening the media")
    search.add_argument("job")
    scoring_args(search)
    status = commands.add_parser("status", help="List jobs or inspect a specific ID")
    status.add_argument("job", nargs="?")
    download = commands.add_parser("download-model", help="Download and verify a pinned visual model")
    download.add_argument("--model", choices=MODELS, default="clip")
    handoff = commands.add_parser("extract", help="Export ordered frames from one candidate context")
    handoff.add_argument("report", type=Path)
    handoff.add_argument("candidate")
    handoff.add_argument("media", type=Path)
    handoff.add_argument("destination", type=Path)
    handoff.add_argument("--max-frames", type=int, default=12)
    handoff.add_argument("--max-edge", type=int, default=512)
    context_cli.arguments(commands)
    editorial_cli.arguments(commands)
    media_cli.arguments(parser, commands)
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
    config = {"interval_us": round(interval * SECOND), "min_interval_us": round(minimum * SECOND),
              "max_edge": edge, "batch": args.batch, "cut_threshold": args.cut_threshold,
              "video_stream": args.video_stream}
    if args.sampling_policy != "stage1":
        config["sampling_policy"] = args.sampling_policy
    return config


def main():
    args = parameters()
    settings = media_cli.configure(args)
    if args.command in media_cli.COMMANDS:
        result = media_cli.execute(args, settings, Control())
        payload = result if isinstance(result, dict) else {"jobs": result}
        print(json.dumps({"schema_version": 1, **payload}))
        return
    if args.command in context_cli.COMMANDS:
        context_cli.execute(args, Control())
        return
    if args.command in editorial_cli.COMMANDS:
        editorial_cli.execute(args, Control())
        return
    if args.command == "download-model":
        print(model_snapshot(args.model, True)[0])
        return
    if args.command == "extract":
        report = json.loads(args.report.read_text(encoding="utf-8"))
        result = extract(report, args.candidate, args.media, args.destination,
                         args.max_frames, args.max_edge, Control().check)
        print(json.dumps({"frames": len(result["frames"]), "output": str(args.destination)}))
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
            isfinite(args.after) and 0.1 <= args.after <= 30 and
            0 < args.budget_percent <= 100 and 0 <= args.quiet_share <= 1):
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
    enhanced = args.retrieval == "context"
    if not enhanced and args.budget_percent != 100:
        raise ValueError("Use context retrieval to enforce an engine duration budget")
    selected = categories(args.category, args.prompt, args.negative, overrides, args.threshold,
                          enhanced=enhanced)
    ranking = selected, args.mode, args.top, args.before, args.after
    if enhanced:
        ranking = (*ranking, Policy(args.budget_percent / 100, args.quiet_share))
    control = Control()
    signal.signal(signal.SIGINT, control.cancel)
    if hasattr(signal, "SIGBREAK"):
        signal.signal(signal.SIGBREAK, control.cancel)
    try:
        with project(args.project) as connection:
            if args.command == "analyze":
                provider = ClipProvider(args.backend, args.precision, args.threads, args.model)
                analyze_sound = not args.no_audio and (args.collect_audio or args.mode in ("audio", "full"))
                result = analyze(connection, args.video, validated_config(args), provider,
                                 analyze_sound, ranking, args.output, control.check, control.report)
            else:
                result = rerank(connection, args.job, lambda meta: restore_provider(meta, args.threads),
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
        print(f"VectoClip: {error}", file=sys.stderr)
        raise SystemExit(1)
