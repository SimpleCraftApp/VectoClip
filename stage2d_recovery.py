"""Verify durable export cancellation and forced worker interruption."""
import argparse
import hashlib
import json
from pathlib import Path
from queue import Queue
import subprocess
import sys
from threading import Thread
from time import monotonic
from uuid import uuid4

from stage0 import atomic_json
from vectoclip.export_queue import stage_path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--ffmpeg", type=Path, required=True)
    parser.add_argument("--ffprobe", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, default=Path("runs/stage2d-recovery"))
    args = parser.parse_args()
    source = args.source.resolve(strict=True)
    root = (args.output_dir / ("run-" + uuid4().hex[:10])).resolve()
    root.mkdir(parents=True)
    config = root / "settings.json"
    atomic_json(config, {"ffmpeg": str(args.ffmpeg.resolve()), "ffprobe": str(args.ffprobe.resolve()),
                         "temporary": str(root / "temp"), "project": str(root / "project.sqlite3")})
    cli = [sys.executable, "-m", "vectoclip", "--media-config", str(config)]
    def call(*words):
        result = subprocess.run([*cli, *map(str, words)], check=True, capture_output=True, encoding="utf-8", timeout=300)
        return json.loads(result.stdout)

    def file_id(path):
        with path.open("rb") as stream:
            return [hashlib.file_digest(stream, "sha256").hexdigest(), path.stat().st_mtime_ns]

    reports = []
    for scenario in ("cancel", "kill"):
        first, second = root / f"{scenario}-first.mp4", root / f"{scenario}-second.mp4"
        plan = root / f"{scenario}.json"
        atomic_json(plan, {"items": [{"clips": [[.5, 1.]], "output": str(first)},
                                    {"clips": [[1., 12.]], "output": str(second)}],
                           "profile": {"codec": "av1", "bitrate_kbps": 16000}})
        job = call("export-enqueue", source, plan)["id"]
        progress = Queue()
        before = file_id(source)
        with (root / f"{scenario}.out").open("w") as output, subprocess.Popen(
                [*cli, "export-run", job], stdout=output, stderr=subprocess.PIPE,
                encoding="utf-8") as worker:
            def read():
                for line in worker.stderr:
                    progress.put(line)
                progress.put(None)
            thread = Thread(target=read, daemon=True)
            thread.start()
            interrupted = False
            try:
                until = monotonic() + 100
                while monotonic() < until:
                    line = progress.get(timeout=max(1, until - monotonic()))
                    if line is None:
                        break
                    try:
                        data = json.loads(line)
                    except ValueError:
                        continue
                    if data.get("item") == 1 and data.get("stage") == "export":
                        if scenario == "kill":
                            worker.kill()
                        else:
                            call("export-cancel", job)
                        interrupted = True
                        break
            finally:
                if not interrupted and worker.poll() is None:
                    worker.kill()
                code = worker.wait(timeout=20)
                thread.join(timeout=5)
        if not interrupted or first.exists() is False or second.exists() or (scenario == "cancel" and code != 130):
            raise RuntimeError(f"The {scenario} test failed to interrupt the second item. Check {root}")
        durable = call("export-status", job)
        first_id = file_id(first)
        staged = stage_path(durable["items"][1])
        bytes_before = staged.stat().st_size if staged.is_file() else 0
        if scenario == "kill":
            # Prove the worker did not leave an encoder with a handle to the stage.
            with staged.open("ab"):
                pass
        recovered = call("export-run", job, "--resume")
        if recovered["state"] != "complete" or file_id(source) != before or file_id(first) != first_id:
            raise RuntimeError(f"{scenario} did not preserve the source and completed batch item")
        reports.append({"scenario": scenario, "exit_code": code, "job_state_before_resume": durable["state"],
                        "item_states_before_resume": [item["state"] for item in durable["items"]],
                        "interrupted_stage_bytes": bytes_before, "source_preserved": True,
                        "first_output_preserved": True, "resumed_validation": recovered["items"][1]["result"]["validation"]})
        atomic_json(root / "report.json", reports)
    print(root / "report.json")


if __name__ == "__main__":
    main()
