"""Verify audio restart and discovery on an isolated copy of an existing visual cache."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
from time import perf_counter, sleep
from uuid import uuid4

from stage0 import atomic_json
from stage2b_eval import checked_run


def copy_project(source, destination):
    with (closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)) as old,
          closing(sqlite3.connect(destination)) as new):
        old.backup(new)


def interrupt(folder, command, timeout):
    log = folder / "interrupted.log"
    started = perf_counter()
    bins = 0
    with log.open("wb", buffering=0) as sink, log.open(encoding="utf-8", errors="replace") as reader:
        child = subprocess.Popen([sys.executable, "-m", "vectoclip", *command,
                                  "--output", str(folder / "interrupted.json")], stdout=sink, stderr=sink)
        try:
            while child.poll() is None and perf_counter() - started < timeout:
                for line in reader:
                    try:
                        item = json.loads(line)
                    except ValueError:
                        continue
                    if item.get("stage") == "audio" and item.get("windows", 0) >= 64 and item["processed_s"] < item["total_s"]:
                        bins = item["windows"]
                        break
                if bins:
                    break
                sleep(.03)
        finally:
            if child.poll() is None:
                child.kill()
            child.wait()
    return {"bins_reported": bins, "seconds": perf_counter() - started, "exit": child.returncode}


def rows(database, job_id):
    with closing(sqlite3.connect(database)) as connection:
        return connection.execute("SELECT * FROM audio WHERE job=? ORDER BY bin", (job_id,)).fetchall()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("media", type=Path)
    parser.add_argument("--seed-project", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, default=Path("runs/stage2c-recovery"))
    parser.add_argument("--timeout", type=float, default=300.)
    args = parser.parse_args()
    output = args.output_dir / f"run-{uuid4().hex[:10]}"
    output.mkdir(parents=True)
    print(output, flush=True)
    paths = {name: output / (name + ".sqlite3") for name in ("clean", "resume")}
    for path in paths.values():
        copy_project(args.seed_project, path)

    def analysis(name):
        return ["--project", str(paths[name]), "analyze", str(args.media), "--quality", "fast", "--interval", "2",
                "--batch", "16", "--backend", "hip", "--precision", "fp16", "--top", "500", "--collect-audio"]

    cold, cold_stats = checked_run(output, "cold", analysis("clean"), args.timeout)
    if not cold or not cold["run"]["video_cache_hit"] or cold["run"]["audio_cache_hit"]:
        raise RuntimeError("Provide the matching native HIP long visual cache with audio still uncollected")
    failed = interrupt(output, analysis("resume"), args.timeout)
    resume, resume_stats = checked_run(output, "resumed", analysis("resume"), args.timeout)
    warm, warm_stats = checked_run(output, "warm", analysis("clean"), args.timeout)
    report, discovery_stats = checked_run(output, "discover", ["--project", str(paths["clean"]), "discover",
        str(output / "cold.json"), "--mode", "multimodal", "--budget-seconds", "20"], args.timeout)
    same = bool(resume and resume["candidates"] == cold["candidates"] and
                rows(paths["clean"], cold["job_id"]) == rows(paths["resume"], resume["job_id"]))
    preserved = bool(warm and warm["run"]["video_cache_hit"] and warm["run"]["audio_cache_hit"] and
                     warm["candidates"] == cold["candidates"])
    success = bool(failed["bins_reported"] and failed["exit"] != 0 and same and preserved and report)
    stats = {"passed": success, "interrupted": failed, "same_recovered_audio_and_rank": same,
             "warm_preserved": preserved, "discovery": discovery_stats,
             "db_bytes": {name: path.stat().st_size for name, path in paths.items()}}
    for name, result, clock in (("cold", cold, cold_stats), ("resumed", resume, resume_stats), ("warm", warm, warm_stats)):
        stats[name] = dict(clock, **{key: result[key] for key in ("run", "audio", "video_execution", "peak_process_ram_bytes")}) if result else clock
    atomic_json(output / "summary.json", stats)
    if not success:
        raise SystemExit("Audio recovery or discovery check failed. See the benchmark summary.")


if __name__ == "__main__":
    main()
