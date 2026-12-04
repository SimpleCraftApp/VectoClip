"""Measure contextual inference, warm reuse and process-death recovery on one plan."""
import argparse
from base64 import b64encode
import json
from pathlib import Path
from shutil import which
import subprocess
import sys
from time import perf_counter, sleep
from uuid import uuid4

from stage0 import atomic_json


def gpu_sampler(process_id, output):
    # Match the worker's WDDM adapter LUID to avoid counting an integrated GPU.
    script = r"""
$paths = '\GPU Process Memory(*)\Dedicated Usage', '\GPU Adapter Memory(*)\Dedicated Usage'
while ($true) {
    $measurements = (Get-Counter $paths -MaxSamples 1 -ErrorAction SilentlyContinue).CounterSamples
    $worker = $measurements | Where-Object { $_.InstanceName -like 'pid_PROCESS_*' -and $_.CookedValue -gt 0 }
    foreach ($entry in $worker) {
        $instance = $entry.InstanceName -replace '^pid_\d+_', ''
        $adapter = $measurements | Where-Object { $_.InstanceName -eq $instance } | Select-Object -First 1
        if ($adapter) {
            @{adapter=$instance; adapter_bytes=[long]$adapter.CookedValue; worker_bytes=[long]$entry.CookedValue} | ConvertTo-Json -Compress
        }
    }
    Start-Sleep -Milliseconds 250
}
""".replace("PROCESS", str(process_id))
    shell = which("pwsh.exe") or "powershell.exe"
    command = b64encode(script.encode("utf-16-le")).decode("ascii")
    return subprocess.Popen([shell, "-NoProfile", "-NonInteractive", "-EncodedCommand", command], stdout=output,
                            stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)


def measure(folder, name, command, seconds, *, interrupt=False, adapter_memory=False):
    output = folder / f"{name}.json"
    log = folder / f"{name}.log"
    counters = folder / f"{name}-adapter.jsonl"
    began = perf_counter()
    interrupted = False
    timed_out = False
    with (log.open("wb") as writer, log.open(encoding="utf-8", errors="replace") as reader,
          counters.open("wb") as samples):
        process = subprocess.Popen([sys.executable, "-m", "vectoclip", *command,
                                    "--output", str(output)], stdout=writer, stderr=writer)
        sampler = None
        try:
            if adapter_memory and sys.platform == "win32":
                sampler = gpu_sampler(process.pid, samples)
            while process.poll() is None:
                if perf_counter() - began > seconds:
                    timed_out = True
                    break
                if interrupt and any('"stage": "context"' in line and '"state": "validated"' in line
                                     for line in reader):
                    interrupted = True
                    break
                sleep(.05)
        finally:
            if process.poll() is None:
                process.kill()
            process.wait()
            if sampler is not None:
                if sampler.poll() is None:
                    sampler.kill()
                sampler.wait()
    record = {"wall_s": perf_counter() - began, "exit_status": process.returncode,
              "interrupted": interrupted, "timed_out": timed_out, "log": str(log)}
    if adapter_memory:
        values = []
        for line in counters.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                values.append(json.loads(line))
            except ValueError:
                continue
        if values:
            record["wddm_peak"] = max(values, key=lambda row: row["adapter_bytes"])
    result = None
    if process.returncode == 0 and output.is_file():
        result = json.loads(output.read_text(encoding="utf-8"))
        record.update({name: result[name] for name in ("run", "execution", "reviewed")})
        record["invalid"] = sum(entry["state"] == "invalid" for entry in result["observations"])
        record["unreadable"] = sum(entry["state"] == "unreadable" for entry in result["observations"])
        record["attempts"] = [attempt for entry in result["observations"] for attempt in entry["attempts"]]
    return record, result


def benchmark(args):
    folder = args.output_dir / f"run-{uuid4().hex[:10]}"
    folder.mkdir(parents=True)
    print(folder, flush=True)
    base = ["context-analyze", str(args.plan), str(args.media), "--profile", args.profile,
            "--model", args.model, "--backend", args.backend, "--precision", args.precision,
            "--prompt-style", args.prompt_style, "--ranking", args.ranking]
    summary = {}

    def run(name, cache, options=(), interrupt=False):
        command = [*base, "--cache", str(folder / f"{cache}.sqlite3"), *options]
        summary[name], result = measure(folder, name, command, args.timeout, interrupt=interrupt,
                                        adapter_memory=args.adapter_memory)
        atomic_json(folder / "summary.json", summary)
        return result

    cold = run("cold", "context")
    if cold is None:
        return False
    warm = run("warm", "context")
    summary["warm_identical"] = bool(warm and warm["rankings"] == cold["rankings"])
    passed = summary["warm_identical"]
    if args.recovery:
        run("interrupted", "recovery", interrupt=True)
        resumed = run("resumed", "recovery")
        summary["recovered"] = bool(summary["interrupted"]["interrupted"] and resumed and
                                    resumed["run"]["cache_hits"] > 0 and resumed["rankings"] == cold["rankings"])
        passed &= summary["recovered"]
    if args.modes:
        for name, options in (("images-4", ["--frames", "4"]),
                              ("video-6", ["--input", "video", "--frames", "6"]),
                              ("images-adaptive-10", ["--sampling", "adaptive", "--frames", "10"])):
            passed &= run(name, "context", options) is not None
    if args.backend == "hip" and args.recovery:
        empty = run("low-vram", "low-vram", ["--gpu-mib", "256"])
        log = Path(summary["low-vram"]["log"]).read_text(encoding="utf-8", errors="replace")
        summary["low_vram_rejected"] = empty is None and "Insufficient free VRAM" in log
        passed &= summary["low_vram_rejected"]
    atomic_json(folder / "summary.json", summary)
    return passed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("media", type=Path)
    parser.add_argument("--output-dir", type=Path, default=Path("runs/stage2b-benchmark"))
    parser.add_argument("--model", choices=["2b", "4b"], default="2b")
    parser.add_argument("--profile", choices=["balanced", "deep"], default="balanced")
    parser.add_argument("--backend", choices=["hip", "cpu"], default="hip")
    parser.add_argument("--precision", choices=["fp16", "bf16", "fp32"], default="bf16")
    parser.add_argument("--prompt-style", choices=["legacy", "direct", "observe"], default="legacy")
    parser.add_argument("--ranking", choices=["refined", "bounded"], default="refined")
    parser.add_argument("--timeout", type=float, default=300.)
    parser.add_argument("--recovery", action="store_true")
    parser.add_argument("--modes", action="store_true")
    parser.add_argument("--adapter-memory", action="store_true", help="Sample Windows WDDM dedicated memory")
    args = parser.parse_args()
    if not benchmark(args):
        raise SystemExit("A benchmark check failed. See the worker logs and summary.")


if __name__ == "__main__":
    main()
