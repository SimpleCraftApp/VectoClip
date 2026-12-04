"""Compare fixed-pool and broad-pool contextual rankings at time budgets."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
from time import perf_counter
from uuid import uuid4

from stage0 import atomic_json, digest
from stage2a_eval import BUDGETS, evaluate_budget, pooled_metrics
from stage2b_diagnostics import inspect
from vectoclip.storage import project

VALIDATION = Path(__file__).resolve().parent / "validation"


def checked_run(folder, label, args, timeout):
    path = folder / f"{label}.json"
    began = perf_counter()
    status = 0
    with (folder / f"{label}.log").open("wb") as log:
        try:
            call = subprocess.run([sys.executable, "-m", "vectoclip", *args,
                                   "--output", str(path)], stdout=log, stderr=log,
                                  timeout=timeout)
            status = call.returncode
        except subprocess.TimeoutExpired:
            status = "timeout"
    timing = {"wall_s": perf_counter() - began, "exit_status": status, "path": str(path)}
    return (json.loads(path.read_text(encoding="utf-8")) if status == 0 else None), timing


def score(ranked, labels):
    return [evaluate_budget(ranked, labels, fraction) for fraction in BUDGETS]


def catalog(split):
    rows = []
    if split in ("all", "regression"):
        rows.extend(dict(item, split="regression") for item in
                    json.loads((VALIDATION / "stage2a.json").read_text(encoding="utf-8"))
                    if item["split"] == "heldout")
    if split in ("all", "fresh"):
        rows.extend(json.loads((VALIDATION / "stage2b.json").read_text(encoding="utf-8")))
    if len({item["title"] for item in rows}) != len(rows) or len({item["sha256"] for item in rows}) != len(rows):
        raise ValueError("Corpus titles and media digests must be unique across splits")
    return rows


def run(args):
    titles = [row for row in catalog(args.split) if not args.source or Path(row["file"]).stem in args.source]
    if not titles:
        raise ValueError("No matching corpus sources")
    output = args.output_dir / f"run-{uuid4().hex[:10]}"
    output.mkdir(parents=True)
    print(output, flush=True)
    visual_project = args.visual_project or output / "visual.sqlite3"
    vlm_cache = args.context_cache or output / "context.sqlite3"
    visual = ["--project", str(visual_project)]
    config = ["--profile", args.profile]
    if args.candidates is not None:
        config.extend(["--max-candidates", str(args.candidates)])
    records = []
    failed = False
    for item in titles:
        stem = Path(item["file"]).stem
        folder = output / stem
        folder.mkdir()
        source = args.media / item["file"]
        row = {"title": item["title"], "split": item["split"], "file": item["file"],
               "results": {}, "status": "incomplete"}
        records.append(row)
        if not source.is_file() or digest(source) != item["sha256"]:
            row["status"] = "source_missing_or_changed"
            failed = True
            atomic_json(output / "summary.json", records)
            continue
        labels = json.loads((VALIDATION / item["annotations"]).read_text(encoding="utf-8"))
        if args.prior_visual and item["split"] == "regression":
            analysis_path = args.prior_visual / stem / "clip" / "context.json"
            report = json.loads(analysis_path.read_text(encoding="utf-8"))
            row["visual"] = {"path": str(analysis_path), "reused": True}
        else:
            report, stats = checked_run(folder, "visual", [*visual, "analyze", str(source),
                                        "--backend", args.backend, "--precision",
                                        "fp16" if args.backend == "hip" else "fp32",
                                        "--retrieval", "context", "--mode", "temporal", "--top", "500"], args.timeout)
            row["visual"] = stats
            if report is None:
                failed = True
                atomic_json(output / "summary.json", records)
                continue
            analysis_path = Path(stats["path"])
        row["results"]["stage2a"] = score(report["candidates"], labels)
        if report["source_sha256"] != item["sha256"]:
            raise ValueError(f"Visual report does not match {item['file']}")
        with project(visual_project, writable=False) as connection:
            row["diagnostic"] = inspect(connection, report, labels, [4, 8, 12, 20, 48, 96])
        for kind in args.pool:
            candidate_plan, stats = checked_run(
                folder, kind + "-plan", [*visual, "context-plan", str(analysis_path),
                                        "--pool", kind, *config], args.timeout)
            row[kind] = {"plan": stats}
            if candidate_plan is None:
                failed = True
                continue
            command = ["context-analyze", stats["path"], str(source),
                       "--cache", str(vlm_cache), "--model", args.model,
                       "--backend", args.backend, "--precision", args.precision, "--input", args.input,
                       "--prompt-style", "legacy", "--ranking", "refined", *config]
            for option, value in (("--frames", args.frames), ("--sampling", args.sampling),
                                  ("--max-new-tokens", args.max_new_tokens)):
                if value is not None:
                    command.extend([option, str(value)])
            if args.custom:
                command.extend(["--custom", args.custom])
            result, measured = checked_run(folder, kind + "-cold", [
                *command, "--raw-output", str(folder / (kind + "-raw.json"))], args.timeout)
            row[kind]["cold"] = measured
            if result is None:
                failed = True
                continue
            row[kind].update(run=result["run"], execution=result["execution"],
                             reviewed=result["reviewed"],
                             invalid=sum(x["state"] == "invalid" for x in result["observations"]),
                             unreadable=sum(x["state"] == "unreadable" for x in result["observations"]))
            for name in ("clip", "vlm", "hybrid", "refined"):
                row["results"][f"{kind}_{name}"] = score(result["rankings"][name], labels)
            if args.warm:
                warm, timings = checked_run(folder, kind + "-warm", command, args.timeout)
                row[kind]["warm"] = timings
                row[kind]["warm_identical"] = bool(warm and warm["rankings"] == result["rankings"])
                if warm:
                    row[kind]["warm_run"] = warm["run"]
                failed |= not row[kind]["warm_identical"]
        row["status"] = "measured" if all("run" in row[k] for k in args.pool) else "incomplete"
        atomic_json(output / "summary.json", records)
    if failed:
        raise SystemExit("An evaluation step failed. See the worker logs and summary.")


def summarize(records):
    buckets = {}
    for title in records:
        for name, results in title["results"].items():
            for result in results:
                k = title["split"], name, result["budget_fraction"]
                buckets.setdefault(k, []).append(result)
    figures = []
    for (split, name, fraction), rows in sorted(buckets.items()):
        minutes = sum(row["evaluated_seconds"] for row in rows) / 60
        figures.append(dict(pooled_metrics(rows, minutes), split=split, pipeline=name, fraction=fraction,
                            quiet_hits=sum(r["quiet_hits"] for r in rows),
                            quiet_positives=sum(r["quiet_positives"] for r in rows),
                            categories={category: pooled_metrics([row["categories"][category] for row in rows
                                                                if category in row["categories"]], minutes)
                                        for category in ("aura", "action", "emotional", "cinematic")}))
    return figures


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    report = commands.add_parser("summarize")
    report.add_argument("summary", type=Path)
    bench = commands.add_parser("run")
    bench.add_argument("--split", choices=["all", "regression", "fresh"], default="all")
    bench.add_argument("--source", action="append")
    bench.add_argument("--media", type=Path, default=Path("runs/corpus"))
    bench.add_argument("--output-dir", type=Path, default=Path("runs/stage2b-eval"))
    bench.add_argument("--prior-visual", type=Path)
    bench.add_argument("--visual-project", type=Path)
    bench.add_argument("--context-cache", type=Path)
    bench.add_argument("--profile", choices=["balanced", "deep"], default="balanced")
    bench.add_argument("--candidates", type=int)
    bench.add_argument("--frames", type=int)
    bench.add_argument("--sampling", choices=["uniform", "adaptive"])
    bench.add_argument("--max-new-tokens", type=int)
    bench.add_argument("--pool", action="append", choices=["fixed", "broad"])
    bench.add_argument("--backend", choices=["hip", "cpu"], default="hip")
    bench.add_argument("--model", choices=["2b", "4b"], default="2b")
    bench.add_argument("--precision", choices=["bf16", "fp16", "fp32"], default="bf16")
    bench.add_argument("--input", choices=["images", "video"], default="images")
    bench.add_argument("--custom")
    bench.add_argument("--warm", action="store_true")
    bench.add_argument("--timeout", type=float, default=1800.)
    args = parser.parse_args()
    if args.command == "summarize":
        print(json.dumps(summarize(json.loads(args.summary.read_text(encoding="utf-8"))), indent=2))
    else:
        if args.prior_visual and not args.visual_project:
            parser.error("--prior-visual requires its original --visual-project")
        args.pool = list(dict.fromkeys(args.pool or ["fixed", "broad"]))
        run(args)


if __name__ == "__main__":
    main()
