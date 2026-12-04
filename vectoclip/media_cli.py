"""Version 1 of the local desktop-facing media commands."""
import json
import os
from pathlib import Path
import signal

from . import export_queue
from .export_media import decoded
from .media_backend import Backend, ENCODERS, inspect
from .media_preview import proxy, thumbnail, usage
from .storage import writer_lock


COMMANDS = ("media-probe", "media-capabilities", "media-validate", "preview", "clip-plan",
            "export", "export-enqueue", "export-run", "export-status", "export-cancel", "media-storage")
RUNTIME_STORAGE = {"model_cache": "HF_HUB_CACHE", "runtime_cache": "PIP_CACHE_DIR", "hf_home": "HF_HOME"}


def arguments(parser, commands):
    parser.add_argument("--media-config", type=Path, help="Read media tools and independent storage paths from JSON")
    probe = commands.add_parser("media-probe", help="Inspect local streams, color and first-frame decode")
    probe.add_argument("media", type=Path)
    probe.add_argument("--video-stream", type=int)
    capabilities = commands.add_parser("media-capabilities", help="Test configured video encoders")
    capabilities.add_argument("--list-only", action="store_true")
    validate = commands.add_parser("media-validate", help="Decode and validate an exported file")
    validate.add_argument("media", type=Path)
    preview = commands.add_parser("preview", help="Generate a cached thumbnail or clip proxy on demand")
    preview.add_argument("media", type=Path)
    preview.add_argument("--video-stream", type=int)
    preview.add_argument("--time", type=float)
    preview.add_argument("--proxy", action="store_true")
    preview.add_argument("--start", type=float, default=0.)
    preview.add_argument("--end", type=float)
    preview.add_argument("--max-edge", type=int)
    plan = commands.add_parser("clip-plan", help="Build an export plan from candidates or local review decisions")
    plan.add_argument("report", type=Path)
    plan.add_argument("--candidate", action="append")
    plan.add_argument("--boundary", choices=("original", "refined", "edited"), default="refined")
    plan.add_argument("--review", type=Path)
    plan.add_argument("--adjust", type=float, nargs=2, action="append")
    plan.add_argument("--montage", action="store_true")
    plan.add_argument("--directory", type=Path)
    plan.add_argument("--stem", default="highlight")
    plan.add_argument("--extension", choices=(".mp4", ".mkv", ".mov", ".webm", ".avi", ".ts"), default=".mp4")
    plan.add_argument("--output-plan", type=Path)
    export = commands.add_parser("export", help="Queue and run an individual precise or quick export")
    export.add_argument("media", type=Path)
    export.add_argument("output", type=Path)
    export.add_argument("--start", type=float, required=True)
    export.add_argument("--end", type=float, required=True)
    export.add_argument("--video-stream", type=int)
    for command in (export, plan):
        command.add_argument("--mode", choices=("quick", "precise"))
        command.add_argument("--provider", choices=ENCODERS)
        command.add_argument("--codec", choices=ENCODERS["cpu"])
        command.add_argument("--color", choices=("preserve", "sdr"))
        for name in ("quality", "max-edge", "audio-kbps", "bitrate-kbps"):
            command.add_argument("--" + name, type=int)
        command.add_argument("--audio", type=tracks)
        command.add_argument("--subtitles", type=tracks)
        command.add_argument("--fallback-cpu", action="store_true", default=None)
        command.add_argument("--fallback-precise", action="store_true", default=None)
    enqueue = commands.add_parser("export-enqueue", help="Queue ordered outputs from a JSON clip plan")
    enqueue.add_argument("media", type=Path)
    enqueue.add_argument("plan", type=Path)
    run = commands.add_parser("export-run", help="Process a queued export, or drain queued jobs")
    run.add_argument("job", nargs="?")
    run.add_argument("--resume", action="store_true")
    status = commands.add_parser("export-status", help="View export jobs, progress and validation")
    status.add_argument("job", nargs="?")
    cancel = commands.add_parser("export-cancel", help="Request cancellation of a queued or running job")
    cancel.add_argument("job")
    storage = commands.add_parser("media-storage", help="Report storage usage or clear abandoned export temporary files")
    storage.add_argument("--clean-temporary", action="store_true")


def tracks(value):
    if value in ("none", "default", "all"):
        return value
    return [int(part) for part in value.split(",")]


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def configure(args):
    inputs = read(args.media_config) if args.media_config else {}
    root = args.media_config.resolve().parent if args.media_config else Path.cwd()
    defaults = {"project": "runs/project.sqlite3", "queue": None, "temporary": "runs/media-tmp",
                "thumbnails": "runs/thumbnails", "proxies": "runs/proxies", "exports": "runs/exports",
                "benchmark_media": "runs/corpus", "thumbnail_limit_mib": 256, "proxy_limit_mib": 4096,
                "ffmpeg": None, "ffprobe": None, "model_cache": None, "runtime_cache": None, "hf_home": None}
    if not isinstance(inputs, dict) or inputs.keys() - defaults.keys():
        raise ValueError("Unknown media configuration keys")
    settings = dict(defaults, **inputs)
    for name, value in settings.items():
        if name.endswith("_mib"):
            if type(value) is not int or not 16 <= value <= 1_048_576:
                raise ValueError(f"{name} must be an integer from 16 through 1048576")
        elif value is not None:
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} must be a nonempty path")
            settings[name] = str((root / value).resolve())
    args.project = (args.project or Path(settings["project"])).resolve()
    settings["project"] = str(args.project)
    settings["queue"] = settings["queue"] or str(args.project.with_name(args.project.stem + ".export.sqlite3"))
    if Path(settings["queue"]) == args.project or Path(settings["queue"]).suffix.lower() != ".sqlite3":
        raise ValueError("The export queue must use a separate .sqlite3 file")
    for key, variable in RUNTIME_STORAGE.items():
        if settings[key]:
            os.environ[variable] = settings[key]
    local_cache = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))
    settings["hf_home"] = settings["hf_home"] or os.environ.get("HF_HOME") or str(local_cache / "huggingface")
    settings["model_cache"] = (settings["model_cache"] or os.environ.get("HF_HUB_CACHE")
                               or str(Path(settings["hf_home"]) / "hub"))
    pip_cache = Path(os.environ["LOCALAPPDATA"]) / "pip" / "Cache" if os.name == "nt" and "LOCALAPPDATA" in os.environ else local_cache / "pip"
    settings["runtime_cache"] = settings["runtime_cache"] or os.environ.get("PIP_CACHE_DIR") or str(pip_cache)
    if inputs.get("temporary"):
        Path(settings["temporary"]).mkdir(parents=True, exist_ok=True)
        os.environ.update(TEMP=settings["temporary"], TMP=settings["temporary"])
    return settings


def profile(args):
    return {key: value for key in export_queue.DEFAULT_PROFILE if (value := getattr(args, key, None)) is not None}


def make_plan(args, settings):
    report = read(args.report)
    if report.get("editorial_version") != 1:
        raise ValueError("Supply a Stage 2C discovery report")
    review = read(args.review) if args.review else None
    if review and (review.get("review_version") != 1 or review.get("source_sha256") != report["source_sha256"]):
        raise ValueError("The local review does not match the discovery report")
    decisions = {item["id"]: item for item in (review or {}).get("decisions", ())}
    ranked = {item["id"]: item for item in report["ranked"]}
    edited = {item["id"]: item for item in [*(report.get("editable") or []), *report["candidates"]]}
    selected = args.candidate or [c["id"] for c in report["candidates"]]
    if args.boundary == "edited" and not args.candidate and review:
        selected = [item["id"] for item in decisions.values() if item["decision"] in ("useful", "missed")]
    if args.adjust and len(args.adjust) != len(selected):
        raise ValueError("Provide one --adjust range per chosen candidate")
    intervals = []
    for i, candidate in enumerate(selected):
        rows = {"original": ranked, "refined": edited, "edited": decisions}[args.boundary]
        entry = rows.get(candidate)
        if entry is None and args.boundary == "refined":
            entry = ranked.get(candidate) if report.get("boundaries") is None else None
        if entry is None:
            raise ValueError(f"No {args.boundary} interval for candidate {candidate}")
        intervals.append(args.adjust[i] if args.adjust else [entry["start_s"], entry["end_s"]])
    if not intervals:
        raise ValueError("Select at least one candidate")
    if not args.stem or Path(args.stem).name != args.stem or any(c in args.stem for c in '\\/:*?"<>|'):
        raise ValueError("Use a simple filename stem")
    base = (args.directory or Path(settings["exports"])).resolve()
    groups = [intervals] if args.montage else [[clip] for clip in intervals]
    return {"schema_version": 1, "source_sha256": report["source_sha256"], "video_stream": report["media"]["video_stream"],
            "profile": profile(args), "items": [{"output": str(base / f"{args.stem}-{i+1:03}{args.extension}"),
                                                 "clips": clips} for i, clips in enumerate(groups)]}


def execute(args, settings, control):
    signal.signal(signal.SIGINT, control.cancel)
    if hasattr(signal, "SIGBREAK"):
        signal.signal(signal.SIGBREAK, control.cancel)
    kind = args.command
    queue = Path(settings["queue"])
    lock = queue.with_name(queue.name + ".worker")
    if kind == "clip-plan":
        result = make_plan(args, settings)
        if args.output_plan:
            if args.output_plan.suffix.lower() != ".json":
                raise ValueError("The clip plan destination must use .json")
            args.output_plan.parent.mkdir(parents=True, exist_ok=True)
            with args.output_plan.open("x", encoding="utf-8") as stream:
                json.dump(result, stream, indent=2, allow_nan=False)
        return result
    check = control.check
    if kind == "media-validate":
        return decoded(args.media.resolve(strict=True), check)
    if kind == "preview" and not args.proxy:
        edge = args.max_edge if args.max_edge is not None else 480
        return thumbnail(args.media.resolve(strict=True), args.video_stream, args.time or 0., edge,
                         Path(settings["thumbnails"]), settings["thumbnail_limit_mib"] * 1048576, check)
    if kind == "media-storage":
        keys = ("project", "queue", "temporary", "thumbnails", "proxies", "exports", "benchmark_media",
                *RUNTIME_STORAGE)
        result = {"locations": {key: usage(settings[key]) for key in keys if settings.get(key)}}
        if args.clean_temporary:
            with export_queue.queue_db(queue) as db, writer_lock(lock):
                result["reclaimed_bytes"] = export_queue.cleanup(db, Backend("", "", Path(settings["temporary"])))
        return result
    if kind in ("media-probe", "media-capabilities", "preview", "export", "export-enqueue", "export-run"):
        backend = Backend.load(settings)
    if kind == "media-probe":
        return inspect(backend, args.media, args.video_stream, check)
    if kind == "media-capabilities":
        return backend.capabilities(check, not args.list_only)
    if kind == "preview":
        edge = args.max_edge if args.max_edge is not None else 720
        return proxy(backend, args.media.resolve(strict=True), args.video_stream, args.start, args.end,
                     edge, Path(settings["proxies"]), settings["proxy_limit_mib"] * 1048576,
                     check, lambda seconds: control.report("proxy", round(seconds * 1_000_000), None))
    protected = {Path(str(path) + ending) for path in (queue, args.project)
                 for ending in ("", "-shm", "-wal", "-journal", ".lock", ".worker")}
    if args.media_config:
        protected.add(args.media_config.resolve())
    if kind in ("export", "export-enqueue") and args.media.resolve() in protected:
        raise ValueError("Source media and project or queue files must differ")
    with export_queue.queue_db(queue) as db:
        if kind == "export-status":
            return export_queue.status(db, args.job)
        if kind == "export-cancel":
            export_queue.cancel(db, args.job)
            return export_queue.status(db, args.job)
        if kind in ("export", "export-enqueue"):
            if kind == "export":
                request = {"profile": profile(args), "video_stream": args.video_stream,
                           "items": [{"output": str(args.output), "clips": [[args.start, args.end]]}]}
            else:
                protected.add(args.plan.resolve())
                request = read(args.plan)
            job = export_queue.enqueue(db, backend, args.media, request, check, protected)
            if kind == "export-enqueue":
                return {"id": job, "state": "queued"}
            control.report("export_queued", 0, None, job_id=job)
            with writer_lock(lock):
                return export_queue.run(db, backend, job, control)
        if args.resume and not args.job:
            raise ValueError("Specify a job ID to resume")
        with writer_lock(lock):
            if args.job:
                return export_queue.run(db, backend, args.job, control, args.resume)
            jobs = [record["id"] for record in export_queue.status(db) if record["state"] == "queued"]
            results = []
            for job in jobs:
                try:
                    results.append(export_queue.run(db, backend, job, control))
                except (RuntimeError, OSError, ValueError):
                    results.append(export_queue.status(db, job))
            return results
