"""CLI for optional audiovisual discovery and the local review report."""
from dataclasses import asdict
import json
from pathlib import Path
import signal

from stage0 import atomic_json
from .discovery import Discovery, MODES, SENSITIVITY, choose, clip_budget, discover, prepare
from .refinement import Boundaries
from .retrieval import union_duration
from .review import write_review
from .scoring import CATEGORIES
from .storage import project

COMMANDS = ("discover", "review")


def arguments(commands):
    rank = commands.add_parser("discover", help="Rank and refine candidates from a saved CLIP analysis")
    rank.add_argument("analysis", type=Path)
    rank.add_argument("--output", type=Path, required=True)
    rank.add_argument("--mode", choices=MODES, default="temporal")
    rank.add_argument("--audio-weight", type=float, default=.5)
    rank.add_argument("--sensitivity", choices=SENSITIVITY, default="medium")
    rank.add_argument("--category", choices=["auto", "custom", *CATEGORIES], default="auto")
    rank.add_argument("--context-report", type=Path)
    rank.add_argument("--selector", choices=["greedy", "diverse"], default="diverse")
    rank.add_argument("--max-clips", type=int, default=12)
    budget = rank.add_mutually_exclusive_group()
    budget.add_argument("--budget-seconds", type=float)
    budget.add_argument("--budget-percent", type=float)
    rank.add_argument("--before", type=float, default=1.)
    rank.add_argument("--after", type=float, default=1.5)
    rank.add_argument("--min-duration", type=float, default=2.)
    rank.add_argument("--max-duration", type=float, default=12.)
    rank.add_argument("--no-refine", action="store_true")
    rank.add_argument("--no-scene-alignment", action="store_true")
    rank.add_argument("--no-onset-alignment", action="store_true")
    rank.add_argument("--no-continuation", action="store_true")
    rank.add_argument("--consolidate", action="store_true")
    review = commands.add_parser("review", help="Generate a local HTML review report")
    review.add_argument("report", type=Path)
    review.add_argument("media", type=Path)
    review.add_argument("--output", type=Path, required=True)


def execute(args, control):
    signal.signal(signal.SIGINT, control.cancel)
    if hasattr(signal, "SIGBREAK"):
        signal.signal(signal.SIGBREAK, control.cancel)
    if args.command == "review":
        write_review(args.report, args.media, args.output, control.check)
        print(json.dumps({"output": str(args.output)}))
        return
    if not 1 <= args.max_clips <= 120:
        raise ValueError("Maximum clip count must be in the range 1–120")
    if args.output.suffix.lower() != ".json":
        raise ValueError("Discovery output must be a .json report")
    database = args.project.resolve()
    protected = {Path(str(database) + suffix) for suffix in ("", "-wal", "-shm", ".lock", "-journal")}
    protected.add(args.analysis.resolve())
    if args.context_report:
        protected.add(args.context_report.resolve())
    if args.output.resolve() in protected:
        raise ValueError("Output must differ from its inputs and the analysis project")
    report = json.loads(args.analysis.read_text(encoding="utf-8"))
    context = json.loads(args.context_report.read_text(encoding="utf-8")) if args.context_report else None
    options = Discovery(args.mode, args.audio_weight, args.sensitivity, args.category)
    boundaries = None if args.no_refine else Boundaries(args.before, args.after, args.min_duration, args.max_duration,
                                                         not args.no_scene_alignment, not args.no_onset_alignment,
                                                         not args.no_continuation, args.consolidate)
    with project(args.project, writable=False) as connection:
        connection.execute("BEGIN")
        ranked, job, audio = discover(connection, report, options, control.check, context)
        if args.output.resolve() == Path(job["path"]).resolve():
            raise ValueError("Output must differ from the source media")
        duration = report["media"]["duration_s"]
        limit = clip_budget(duration, args.budget_seconds, args.budget_percent)
        use_audio = args.mode in ("multimodal", "audio-score") and args.audio_weight > 0
        ready = prepare(ranked, connection, job, boundaries, audio=use_audio, check=control.check)
        selected = choose(ready, limit, args.max_clips, args.selector, args.category == "auto")
    control.check()
    used = union_duration((item["start_s"], item["end_s"]) for item in selected)
    result = {name: report[name] for name in ("job_id", "source_sha256", "media", "model", "search")}
    result.update(editorial_version=1, discovery=asdict(options), audio=audio,
                  boundaries=asdict(boundaries) if boundaries else None, selector=args.selector,
                  budget_s=limit, used_s=used, max_clips=args.max_clips, ranked=ranked, candidates=selected,
                  editable=ready if boundaries else None, eligible_after_refinement=len(ready), contextual=bool(context))
    atomic_json(args.output, result)
    print(json.dumps({"output": str(args.output), "ranked": len(ranked), "selected": len(selected), "used_s": used}))
