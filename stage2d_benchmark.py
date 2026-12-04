"""Measure real export execution on Windows, including process RAM and GPU memory."""
import argparse
from ctypes import WinDLL, Structure, Union, byref, c_byte, c_double, c_int64, c_void_p, sizeof
from ctypes import wintypes as win
from dataclasses import replace
import json
from pathlib import Path
import re
import subprocess
from threading import Event, Thread
from time import perf_counter
from uuid import uuid4

from stage0 import atomic_json
from vectoclip.export_media import run_precise
from vectoclip.export_queue import DEFAULT_PROFILE
from vectoclip.media_backend import Backend, ENCODERS, inspect


class ProcessMemory(Structure):
    _fields_ = [("size", win.DWORD), ("faults", win.DWORD), ("peak_working_set", c_void_p),
                ("working_set", c_void_p), ("other", c_void_p * 6)]


class CounterValue(Union):
    _fields_ = [("large", c_int64), ("floating", c_double)]


class CounterData(Structure):
    _fields_ = [("status", win.DWORD), ("value", CounterValue)]


class CounterItem(Structure):
    _fields_ = [("name", win.LPWSTR), ("data", CounterData)]


class DedicatedMemory:
    def __init__(self):
        self.pdh = WinDLL("pdh")
        self.query, self.counter = win.HANDLE(), win.HANDLE()
        self.pdh.PdhOpenQueryW.argtypes = (win.LPCWSTR, c_void_p, c_void_p)
        self.pdh.PdhAddEnglishCounterW.argtypes = (win.HANDLE, win.LPCWSTR, c_void_p, c_void_p)
        self.pdh.PdhCollectQueryData.argtypes = (win.HANDLE,)
        self.pdh.PdhCloseQuery.argtypes = (win.HANDLE,)
        self.pdh.PdhGetFormattedCounterArrayW.argtypes = (win.HANDLE, win.DWORD, c_void_p, c_void_p, c_void_p)
        if self.pdh.PdhOpenQueryW(None, None, byref(self.query)):
            raise OSError("Cannot open the Windows GPU counters")
        if self.pdh.PdhAddEnglishCounterW(self.query, r"\GPU Process Memory(*)\Dedicated Usage", None,
                                        byref(self.counter)):
            self.close()
            raise OSError("Windows GPU dedicated-memory counter is unavailable")

    def sample(self, pid):
        if self.pdh.PdhCollectQueryData(self.query):
            return None
        size, count = win.DWORD(), win.DWORD()
        self.pdh.PdhGetFormattedCounterArrayW(self.counter, 0x400, byref(size), byref(count), None)
        if not size.value:
            return None
        buffer = (c_byte * size.value)()
        if self.pdh.PdhGetFormattedCounterArrayW(self.counter, 0x400, byref(size), byref(count), buffer):
            return None
        items = (CounterItem * count.value).from_buffer(buffer)
        matches = [item.data.value.large for item in items if item.name.startswith(f"pid_{pid}_")
                   and item.data.status <= 1]
        return sum(matches) if matches else None

    def close(self):
        self.pdh.PdhCloseQuery(self.query)


class Measures:
    def __init__(self):
        self.rows = []

    def __call__(self, worker):
        stop = Event()
        winmem = WinDLL("psapi").GetProcessMemoryInfo
        winmem.argtypes = (win.HANDLE, c_void_p, win.DWORD)
        memory = ProcessMemory()
        memory.size = sizeof(memory)
        dedicated = None
        try:
            dedicated = DedicatedMemory()
        except OSError:
            pass
        reading = {"peak_process_ram_bytes": 0, "sampled_peak_dedicated_vram_bytes": None}
        start = perf_counter()

        def sample():
            try:
                while not stop.is_set():
                    if winmem(int(worker._handle), byref(memory), memory.size):
                        reading["peak_process_ram_bytes"] = max(reading["peak_process_ram_bytes"],
                                                                memory.peak_working_set or 0)
                    sample = dedicated.sample(worker.pid) if dedicated else None
                    if sample is not None:
                        peak = reading["sampled_peak_dedicated_vram_bytes"] or 0
                        reading["sampled_peak_dedicated_vram_bytes"] = max(peak, sample)
                    stop.wait(.05)
            finally:
                if dedicated:
                    dedicated.close()

        thread = Thread(target=sample)
        thread.start()

        def finish():
            elapsed = perf_counter() - start
            stop.set()
            thread.join()
            self.rows.append(dict(reading, encode_wall_s=elapsed))

        return finish


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--ffmpeg", type=Path, required=True)
    parser.add_argument("--ffprobe", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, default=Path("runs/stage2d-benchmark"))
    parser.add_argument("--provider", choices=("cpu", "amf"), action="append")
    parser.add_argument("--start", type=float, default=1.)
    parser.add_argument("--end", type=float, default=13.)
    args = parser.parse_args()
    root = args.output_dir / ("run-" + uuid4().hex[:10])
    root.mkdir(parents=True)
    backend = Backend.load({"ffmpeg": str(args.ffmpeg), "ffprobe": str(args.ffprobe), "temporary": root / "temp"})
    source = args.source.resolve(strict=True)
    media = inspect(backend, source, None, lambda: None)
    report = {"source": str(source), "source_format": media["streams"][0], "profiles": []}
    for provider in args.provider or ("cpu", "amf"):
        for codec in ENCODERS[provider]:
            measure = Measures()
            runner = replace(backend, monitor=measure)
            profile = dict(DEFAULT_PROFILE, provider=provider, codec=codec, bitrate_kbps=20_000)
            target = root / f"{provider}-{codec}.mp4"
            row = {"provider": provider, "codec": codec, "requested_kbps": profile["bitrate_kbps"]}
            started = perf_counter()
            try:
                result = run_precise(runner, source, media, args.start, args.end, [], target, profile,
                                     lambda: None, lambda _: None)
                row.update(result, total_wall_s=perf_counter() - started, **measure.rows[0])
                row["frames_per_second_encode"] = result["validation"]["video"]["frames"] / row["encode_wall_s"]
                graph = ("[0:v]setpts=PTS-STARTPTS[out];"
                         f"[1:v]trim=start={args.start}:end={args.end},setpts=PTS-STARTPTS[ref];[out][ref]psnr")
                # PSNR reports on stderr. Capture it separately from encoding measurements.
                proc = subprocess.run([backend.ffmpeg, "-hide_banner", "-nostats", "-threads", "2", "-i", str(target),
                                       "-threads", "2", "-i", str(source), "-filter_complex_threads", "2",
                                       "-filter_complex", graph, "-an", "-f", "null", "-"],
                                      capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
                match = re.search(r"average:([\d.]+|inf)", proc.stderr)
                row["psnr_db"] = match[1] if proc.returncode == 0 and match else None
            except (OSError, ValueError, RuntimeError) as error:
                row.update(error=str(error), measures=measure.rows)
            report["profiles"].append(row)
            atomic_json(root / "report.json", report)
            print(json.dumps(row), flush=True)
    print(root / "report.json")


if __name__ == "__main__":
    main()
