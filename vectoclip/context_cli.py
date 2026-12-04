"""Command-line interface for the optional contextual stage."""
from dataclasses import replace
import json
from pathlib import Path
import signal
import sys

from stage0 import atomic_json
from .advisory import RANKINGS, diverse_select
from .candidates import PROFILES, adaptive_plan, plan, validate_profile
from .contextual import run, select
from .reasoning import PROMPT_STYLES
from .scoring import CATEGORIES
from .storage import project
from .vlm import MODELS, Qwen, download

COMMANDS = ("context-plan", "context-analyze", "context-select", "download-context-model")


def arguments(commands):
    planner = commands.add_parser("context-plan", help="Plan a bounded shortlist from a cached visual job")
    planner.add_argument("analysis", type=Path)
    planner.add_argument("--pool", choices=["adaptive", "broad", "fixed"], default="adaptive")
    planner.add_argument("--output", type=Path, required=True)
    selection = commands.add_parser("context-select", help="Select from a cached visual plan without running a VLM")
    selection.add_argument("plan", type=Path)
    selection.add_argument("--output", type=Path, required=True)
    inference = commands.add_parser("context-analyze", help="Run or resume local VLM analysis of a plan")
    inference.add_argument("plan", type=Path)
    inference.add_argument("media", type=Path)
    inference.add_argument("--cache", type=Path, default=Path("runs/context.sqlite3"))
    inference.add_argument("--output", type=Path, required=True)
    inference.add_argument("--raw-output", type=Path)
    inference.add_argument("--model", choices=MODELS, default="2b")
    inference.add_argument("--backend", choices=["hip", "cpu"], default="hip")
    inference.add_argument("--precision", choices=["bf16", "fp16", "fp32"], default="bf16")
    inference.add_argument("--input", choices=["images", "video"], default="images")
    inference.add_argument("--gpu-mib", type=int, default=12288)
    inference.add_argument("--custom")
    inference.add_argument("--ranking", choices=["clip", "vlm", "hybrid", "refined", *RANKINGS], default="bounded")
    inference.add_argument("--prompt-style", choices=PROMPT_STYLES, default="direct")
    for parser, default in ((inference, "greedy"), (selection, "diverse")):
        parser.add_argument("--selector", choices=["greedy", "diverse"], default=default)
        parser.add_argument("--budget-percent", type=float, default=10.)
        parser.add_argument("--category", choices=[*CATEGORIES, "custom"])
    inference.add_argument("--max-new-tokens", type=int)
    inference.add_argument("--frames", type=int)
    inference.add_argument("--edge", type=int)
    inference.add_argument("--sampling", choices=["uniform", "adaptive"])
    planner.add_argument("--radius", type=float)
    for parser in (planner, inference):
        parser.add_argument("--profile", choices=PROFILES, default="balanced")
        parser.add_argument("--max-candidates", type=int)
    model = commands.add_parser("download-context-model", help="Download an explicitly selected pinned VLM")
    model.add_argument("--model", choices=MODELS, default="2b")


def contextual_profile(args):
    defaults = PROFILES[args.profile]
    overrides = {"candidates": args.max_candidates, "frames": getattr(args, "frames", None),
                 "edge": getattr(args, "edge", None), "radius": getattr(args, "radius", None),
                 "sampling": getattr(args, "sampling", None),
                 "new_tokens": getattr(args, "max_new_tokens", None)}
    profile = replace(defaults, **{name: value for name, value in overrides.items() if value is not None})
    validate_profile(profile)
    return profile


def progress(phase, number, total, **detail):
    print(json.dumps({"stage": phase, "processed": number, "total": total, **detail}),
          file=sys.stderr, flush=True)


def execute(args, control):
    if args.command == "download-context-model":
        print(download(args.model)[0])
        return
    if args.command == "context-select":
        if args.output.resolve() == args.plan.resolve() or not 0 < args.budget_percent <= 100:
            raise ValueError("Use a separate output path and a budget greater than 0% and at most 100%")
        document = json.loads(args.plan.read_text(encoding="utf-8"))
        if document.get("plan_version") != 1:
            raise ValueError("Use a context plan")
        ranked = document.get("visual_candidates")
        if ranked is None:
            ranked = [c for c in document["candidates"] if c["provenance"].get("origin") == "clip"]
        ranked = sorted(ranked, key=lambda c: (-c["relevance"], c["timestamp_s"], c["id"]))
        duration = document["media"]["duration_s"]
        fraction = args.budget_percent / 100
        picks = (diverse_select(ranked, duration * fraction, args.category) if args.selector == "diverse"
                 else select(ranked, duration, fraction, args.category))
        result = {name: document[name] for name in ("schema_version", "job_id", "source_sha256", "media", "model")}
        result.update(candidates=picks, final_fraction=fraction, selector=args.selector)
        atomic_json(args.output, result)
        print(json.dumps({"candidates": len(picks), "output": str(args.output)}))
        return
    profile = contextual_profile(args)
    if args.command == "context-plan":
        database = args.project.resolve()
        protected = {Path(str(database) + suffix) for suffix in ("", "-wal", "-shm", ".lock", "-journal")}
        if args.output.resolve() in protected | {args.analysis.resolve()}:
            raise ValueError("Plan output overlaps the project or visual report")
        report = json.loads(args.analysis.read_text(encoding="utf-8"))
        with project(args.project, writable=False) as connection:
            result = (adaptive_plan(connection, report, profile) if args.pool == "adaptive"
                      else plan(connection, report, profile, broad=args.pool == "broad"))
        atomic_json(args.output, result)
        print(json.dumps({"candidates": len(result["candidates"]), "output": str(args.output)}))
        return
    if not 256 <= args.gpu_mib <= 131072:
        raise ValueError("GPU memory ceiling must be in the range 256–131072 MiB")
    if args.category == "custom" and not args.custom:
        raise ValueError("Custom category selection needs a --custom prompt")
    category = args.category or ("custom" if args.custom else None)
    paths = [args.media, args.plan, args.cache, args.output]
    if args.raw_output is not None:
        paths.append(args.raw_output)
    resolved = [path.resolve() for path in paths]
    if len(set(resolved)) != len(resolved):
        raise ValueError("Context input, database and output paths must be distinct")
    database = args.cache.resolve()
    sidecars = {Path(str(database) + suffix) for suffix in ("-wal", "-shm", ".lock", "-journal")}
    frames = database.with_name(database.name + "-frames")
    if any(path in sidecars or path.is_relative_to(frames) for path in resolved if path != database):
        raise ValueError("Context input or output overlaps the cache sidecars or frame directory")
    source = args.media.resolve(strict=True)
    plan_data = json.loads(args.plan.read_text(encoding="utf-8"))
    provider = Qwen(args.model, args.backend, args.precision, args.input, args.gpu_mib)
    signal.signal(signal.SIGINT, control.cancel)
    if hasattr(signal, "SIGBREAK"):
        signal.signal(signal.SIGBREAK, control.cancel)
    result = run(plan_data, source, args.cache, provider, profile, args.custom, control.check, progress,
                 fraction=args.budget_percent / 100, category=category,
                 raw_output=args.raw_output, mode=args.ranking, prompt_style=args.prompt_style, selector=args.selector)
    atomic_json(args.output, result)
    print(json.dumps({"candidates": len(result["candidates"]), "reviewed": result["reviewed"],
                      "output": str(args.output)}))
