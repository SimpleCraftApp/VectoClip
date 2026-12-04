"""Evaluate adaptive planning and advisory scoring without changing the archived evaluator."""
import argparse
from dataclasses import replace
import json
from pathlib import Path
from uuid import uuid4

from stage0 import atomic_json, digest
from stage2a_eval import BUDGETS, evaluate_budget, fit_budget, validate_labels
from stage2b_diagnostics import MIN_IOU, ideal_durations, one_to_one
from stage2b_eval import VALIDATION, catalog, checked_run, score, summarize
from vectoclip.advisory import advisory_rankings, diverse_select, positive
from vectoclip.candidates import PROFILES, adaptive_plan, plan
from vectoclip.scoring import overlap
from vectoclip.storage import project


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def scoped(candidates, windows):
    return fit_budget(candidates, windows, 1.)[0]


def optimized_scores(ranked, labels):
    windows = validate_labels(labels)
    duration = sum(w["end_s"] - w["start_s"] for w in windows)
    clipped = scoped(ranked, windows)
    return [evaluate_budget(diverse_select(clipped, duration * fraction), labels, fraction) for fraction in BUDGETS]


def ceiling(document, labels):
    windows = validate_labels(labels)
    annotations = labels["highlights"]

    def editorial_match(context, truth):
        left = max(context["start_s"], truth["start_s"])
        right = min(context["end_s"], truth["end_s"])
        common = max(0., right - left)
        length = max(common, 1.5)
        return (length <= context["end_s"] - context["start_s"] and
                common / (truth["end_s"] - truth["start_s"] + length - common) >= MIN_IOU)

    reviewed = document["candidates"]
    contexts = scoped([dict(c, start_s=c["context_start_s"], end_s=c["context_end_s"])
                       for c in reviewed], windows)
    return {"reviews": len(reviewed),
            "proposals": one_to_one(scoped(reviewed, windows), annotations,
                                    lambda item, truth: overlap(item, truth) >= MIN_IOU),
            "contexts": one_to_one(contexts, annotations, editorial_match)}


def compare_results(row, labels, visual, archived, current):
    windows = validate_labels(labels)
    duration = sum(w["end_s"] - w["start_s"] for w in windows)
    options = {"clip_full": visual}
    if archived:
        ranked = archived["rankings"]
        options.update({"old_shortlist_clip": ranked["clip"], "old_hybrid": ranked["hybrid"],
                        "old_refined": ranked["refined"]})
        options["old_evidence_bounded"] = advisory_rankings(visual, ranked["clip"], archived["observations"])["bounded"]
    if current:
        options["new_shortlist_clip"] = current["rankings"]["clip"]
        options.update({name: current["rankings"][name] for name in ("boost", "bounded", "guarded")})
        options["new_prompt_old_hybrid"] = current["rankings"]["hybrid"]
        row["results"]["diverse"] = optimized_scores(options["bounded"], labels)
        row["results"]["clip_diverse"] = optimized_scores(visual, labels)
    row["results"].update({name: score(ranked, labels) for name, ranked in options.items()})
    # Keep a historical baseline at the old refined output's actual duration on each title.
    if archived:
        used = row["results"]["old_refined"][1]["used_seconds"]
        budget = used / duration
        row["matched_duration"] = {"old_used_seconds": used, "budget_fraction": budget, "scores": {}}
        for name, ranked in options.items():
            row["matched_duration"]["scores"][name] = evaluate_budget(ranked, labels, budget)

    if current:
        observations = {entry["candidate_id"]: entry for entry in current["observations"]}
        clipped = {name: scoped(items, windows) for name, items in options.items()}
        picks = fit_budget(options["bounded"], windows, .10)[0]
        row["events"] = []
        for truth in labels["highlights"]:
            def matches(items):
                return [c for c in items if overlap(c, truth) >= MIN_IOU]

            reviewed = []
            for candidate in matches(clipped["new_shortlist_clip"]):
                observation = observations[candidate["id"]]
                reply = observation.get("result")
                reviewed.append({"id": candidate["id"], "state": observation["state"],
                                 "category": reply["category"] if reply else None,
                                 "bonus_eligible": positive(reply)})
            row["events"].append({"truth": truth, "full_clip_proposals": len(matches(clipped["clip_full"])),
                                  "reviewed_matches": reviewed, "survives_legacy_filter": bool(matches(clipped["new_prompt_old_hybrid"])),
                                  "available_to_bounded": bool(matches(clipped["bounded"])),
                                  "selected_at_10_percent": bool(matches(picks)),
                                  "correct_category_at_10_percent": any(c["category"] == truth["category"] for c in matches(picks))})


def metrics(current):
    observations = current["observations"]
    replies = [row["result"] for row in observations if "result" in row]
    timing = current["run"]
    return {"reviews": len(observations), "valid": len(replies), "boosted": sum(positive(reply) for reply in replies),
            "ordinary": sum(reply["category"] == "ordinary" for reply in replies),
            "invalid": sum(row["state"] == "invalid" for row in observations),
            "unreadable": sum(row["state"] == "unreadable" for row in observations),
            "timing": timing, "execution": current["execution"]}


def run(args):
    fresh = read(VALIDATION / "stage2b1.json") if args.split in ("all", "new") else []
    prior = catalog("all") if args.split in ("all", "regression") else []
    titles = [entry for entry in [*prior, *fresh] if not args.source or Path(entry["file"]).stem in args.source]
    if not titles:
        raise ValueError("No matching corpus sources")
    if len({entry["title"] for entry in [*prior, *fresh]}) != len([*prior, *fresh]) or len(
            {entry["sha256"] for entry in [*prior, *fresh]}) != len([*prior, *fresh]):
        raise ValueError("Each film must belong to exactly one split")
    out = args.output_dir / f"run-{uuid4().hex[:10]}"
    out.mkdir(parents=True)
    print(out, flush=True)
    profiles = sorted({4, 8, 12, 20, args.candidates})
    results = []
    for item in titles:
        file = Path(item["file"])
        source = args.media / file
        folder = out / file.stem
        folder.mkdir()
        if not source.is_file() or digest(source) != item["sha256"]:
            raise ValueError(f"Missing source or wrong digest for {source}")
        labels = read(VALIDATION / item["annotations"])
        historic = (args.stage2a_runs if item["split"] == "regression" else args.stage2b_runs
                    if item["split"] == "fresh" else None)
        db = (args.stage2a_project if item["split"] == "regression" else args.stage2b_project
              if item["split"] == "fresh" else args.fresh_project)
        archived = None
        if historic:
            report_path = historic / file.stem / ("clip/context.json" if item["split"] == "regression" else "visual.json")
            visual = read(report_path)
            old = (args.stage2b_regression if item["split"] == "regression" else args.stage2b_runs)
            if old:
                archived = read(old / file.stem / "broad-cold.json")
        else:
            visual, timing = checked_run(folder, "visual", ["--project", str(db), "analyze", str(source),
                                         "--backend", args.backend, "--precision", "fp16" if args.backend == "hip" else "fp32",
                                         "--retrieval", "context", "--mode", "temporal", "--top", "500"], args.timeout)
            if visual is None:
                raise RuntimeError(f"Visual analysis failed. See {timing['path']}")
        if visual["source_sha256"] != item["sha256"] or (archived and archived["source_sha256"] != item["sha256"]):
            raise ValueError(f"A cached report has the wrong source digest for {source}")
        budgets = {}
        with project(db, writable=False) as connection:
            for limit in profiles:
                profile = replace(PROFILES["balanced"], candidates=limit)
                wide = adaptive_plan(connection, visual, profile)
                fixed = plan(connection, visual, profile)
                budgets[str(limit)] = {"adaptive": ceiling(wide, labels), "legacy": ceiling(fixed, labels)}
                if limit == args.candidates:
                    chosen = wide
        plan_path = folder / "adaptive-plan.json"
        atomic_json(plan_path, chosen)
        duration = sum(w["end_s"] - w["start_s"] for w in validate_labels(labels))
        row = {"title": item["title"], "split": "new" if item["split"] == "new" else f"prior_{item['split']}",
               "file": item["file"], "ceilings": budgets, "positives": len(labels["highlights"]),
               "duration_ceiling": ideal_durations(labels["highlights"], duration), "results": {}}
        current = None
        if not args.plan_only:
            command = ["context-analyze", str(plan_path), str(source), "--cache", str(args.context_cache),
                       "--backend", args.backend, "--precision", "bf16" if args.backend == "hip" else "fp32",
                       "--prompt-style", args.prompt_style, "--max-candidates", str(args.candidates)]
            current, timing = checked_run(folder, "context", [*command, "--raw-output", str(folder / "raw.json")], args.timeout)
            if current is None:
                raise RuntimeError(f"Contextual analysis failed. See {timing['path']}")
            row["worker"] = dict(timing, **metrics(current))
            if args.warm:
                warm, elapsed = checked_run(folder, "warm", command, args.timeout)
                if warm is None or warm["rankings"] != current["rankings"]:
                    raise RuntimeError(f"Warm contextual rankings changed. See {elapsed['path']}")
                row["warm"] = dict(elapsed, **metrics(warm))
        compare_results(row, labels, chosen["visual_candidates"], archived, current)
        results.append(row)
        atomic_json(out / "summary.json", results)


def replay(summary_path, output):
    """Add the CLIP-only selector control and observed prompt cost by shortlist prefix."""
    if summary_path.resolve() == output.resolve():
        raise ValueError("Use a separate output for the replay")
    rows = read(summary_path)
    entries = {entry["file"]: entry for entry in [*catalog("all"), *read(VALIDATION / "stage2b1.json")]}
    fields = ("preprocess_s", "upload_s", "prefill_and_first_token_s", "decode_s")
    for row in rows:
        folder = summary_path.parent / Path(row["file"]).stem
        labels = read(VALIDATION / entries[row["file"]]["annotations"])
        visual = read(folder / "adaptive-plan.json")["visual_candidates"]
        row["results"]["clip_diverse"] = optimized_scores(visual, labels)
        result_path = folder / "context.json"
        if not result_path.is_file():
            continue
        observations = read(result_path)["observations"]
        row["observed_prefixes"] = {}
        for limit in (4, 8):
            attempts = [a for entry in observations[:limit] for a in entry["attempts"]]
            row["observed_prefixes"][str(limit)] = {"reviews": len(observations[:limit]),
                                                     "attempts": len(attempts),
                                                     "model_attempt_seconds": sum(a[k] for a in attempts for k in fields)}
    atomic_json(output, rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("summarize").add_argument("summary", type=Path)
    offline = commands.add_parser("replay")
    offline.add_argument("summary", type=Path)
    offline.add_argument("--output", type=Path, required=True)
    bench = commands.add_parser("run")
    bench.add_argument("--split", choices=["regression", "new", "all"], default="all")
    bench.add_argument("--source", action="append")
    bench.add_argument("--plan-only", action="store_true")
    bench.add_argument("--warm", action="store_true")
    bench.add_argument("--backend", choices=["hip", "cpu"], default="hip")
    bench.add_argument("--prompt-style", choices=["direct", "observe"], default="direct")
    bench.add_argument("--candidates", type=int, default=8)
    bench.add_argument("--timeout", type=float, default=900.)
    for name, default in (("media", "runs/corpus"), ("output-dir", "runs/stage2b1-eval"),
                          ("fresh-project", "runs/stage2b1-visual.sqlite3"),
                          ("context-cache", "runs/stage2b1-context.sqlite3"),
                          ("stage2a-project", "runs/stage2a-corpus.sqlite3"),
                          ("stage2b-project", "runs/stage2b-visual.sqlite3")):
        bench.add_argument(f"--{name}", type=Path, default=Path(default))
    for name in ("stage2a-runs", "stage2b-runs", "stage2b-regression"):
        bench.add_argument(f"--{name}", type=Path)
    args = parser.parse_args()
    if args.command == "summarize":
        print(json.dumps(summarize(read(args.summary)), indent=2))
    elif args.command == "replay":
        replay(args.summary, args.output)
    else:
        run(args)


if __name__ == "__main__":
    main()
