"""Local FFmpeg tooling, source inspection and encoder execution checks."""
from collections import deque
from dataclasses import dataclass
from fractions import Fraction
import json
import os
from pathlib import Path
from queue import Empty, Queue
import shutil
import subprocess
from tempfile import TemporaryFile
from threading import Thread
from time import monotonic
from typing import Callable

import av

from .child_process import bind_child
from .media import DecodeHealth, SECOND, timestamp


ENCODERS = {
    "cpu": {"h264": "libx264", "hevc": "libx265", "av1": "libsvtav1"},
    "amf": {"h264": "h264_amf", "hevc": "hevc_amf", "av1": "av1_amf"},
    "nvenc": {"h264": "h264_nvenc", "hevc": "hevc_nvenc", "av1": "av1_nvenc"},
    "qsv": {"h264": "h264_qsv", "hevc": "hevc_qsv", "av1": "av1_qsv"},
}
CONTAINERS = {".mp4": "mp4", ".mov": "mov", ".mkv": "matroska", ".webm": "webm",
              ".avi": "avi", ".ts": "mpegts"}
HDR_TRANSFERS = {"smpte2084": "hdr10-pq", "arib-std-b67": "hlg"}
COLOR_OPTIONS = {"color_primaries": "-color_primaries", "color_space": "-colorspace",
                 "color_transfer": "-color_trc", "color_range": "-color_range"}


def progress_seconds(line):
    name, _, value = line.strip().partition("=")
    if name == "out_time_us" and value.lstrip("-").isdigit():
        resolved = int(value)
        # FFmpeg can emit a numeric no-timestamp sentinel before it muxes any packet.
        if abs(resolved) < 10**15:
            return max(0, resolved) / SECOND


def executable(configured, name):
    configured = configured or shutil.which(name)
    if not configured:
        raise ValueError(f"Set {name} in the media configuration or add it to PATH")
    path = Path(configured).resolve(strict=True)
    if not path.is_file() or (os.name == "nt" and path.suffix.lower() != ".exe"):
        raise ValueError(f"Select a local {name} executable")
    return str(path)


@dataclass(frozen=True)
class Backend:
    ffmpeg: str
    ffprobe: str
    temporary: Path
    monitor: Callable | None = None

    @classmethod
    def load(cls, settings):
        return cls(executable(settings.get("ffmpeg"), "ffmpeg"), executable(settings.get("ffprobe"), "ffprobe"),
                   Path(settings["temporary"]).resolve())

    def command(self, args, *, tool=None, check=lambda: None, progress=None, timeout=None):
        """Stream a bounded tail, and always stop the codec process on cancellation."""
        self.temporary.mkdir(parents=True, exist_ok=True)
        is_encode = progress is not None
        prefix = ["-hide_banner", "-loglevel", "error", "-nostdin", "-nostats", "-progress", "pipe:1"]
        argv = [tool or self.ffmpeg, *(prefix if is_encode else []), *map(str, args)]
        queue = Queue(maxsize=64)
        output = deque(maxlen=64)
        env = dict(os.environ, TEMP=str(self.temporary), TMP=str(self.temporary))
        with TemporaryFile(dir=self.temporary) as errors:
            with subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=errors,
                                  text=True, encoding="utf-8", errors="replace", env=env,
                                  creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)) as process, bind_child(process):
                measure = self.monitor(process) if self.monitor and is_encode else None
                def read():
                    for line in process.stdout:
                        queue.put(line)
                    queue.put(None)

                reader = Thread(target=read, daemon=True)
                reader.start()
                deadline = monotonic() + timeout if timeout else None
                last_advance, latest_time = monotonic(), -1.
                data = []
                size = 0
                try:
                    while True:
                        check()
                        if deadline and monotonic() >= deadline:
                            raise RuntimeError("Media tool timed out")
                        if is_encode and monotonic() - last_advance > 90:
                            raise RuntimeError("The encoder stopped advancing for 90 seconds. Try a different export profile.")
                        try:
                            line = queue.get(timeout=.10)
                        except Empty:
                            continue
                        if line is None:
                            break
                        if is_encode:
                            output.append(line)
                            if (seconds := progress_seconds(line)) is not None:
                                if seconds > latest_time:
                                    latest_time, last_advance = seconds, monotonic()
                                progress(seconds)
                        else:
                            size += len(line)
                            if size > 8_000_000:
                                raise ValueError("Media tool output exceeded its inspection limit")
                            data.append(line)
                    process.wait(timeout=5)
                finally:
                    if process.poll() is None:
                        process.kill()
                        process.wait()
                    while reader.is_alive():
                        try:
                            queue.get(timeout=.10)
                        except Empty:
                            pass
                        reader.join(timeout=.01)
                    if measure:
                        measure()
            errors.seek(max(0, errors.tell() - 8192))
            diagnostic = errors.read().decode("utf-8", "replace").strip()
        if process.returncode:
            raise RuntimeError(f"Media tool failed ({process.returncode}): {diagnostic or ''.join(output).strip()}")
        return "".join(data)

    def probe(self, path, *flags, check=lambda: None):
        return json.loads(self.command(["-v", "error", "-protocol_whitelist", "file", *flags, "-of", "json",
                                        path.resolve(strict=True)], tool=self.ffprobe, check=check, timeout=120))

    def capabilities(self, check, execute=True):
        listing = self.command(["-hide_banner", "-encoders"], check=check, timeout=15)
        available = {line.split()[1] for line in listing.splitlines() if line.startswith(" V") and len(line.split()) > 2}
        records = []
        for provider, codecs in ENCODERS.items():
            for codec, encoder in codecs.items():
                result = {"provider": provider, "codec": codec, "encoder": encoder,
                          "state": "advertised" if encoder in available else "unavailable"}
                if execute and result["state"] == "advertised":
                    try:
                        self.command(["-f", "lavfi", "-i", "testsrc2=s=720x480:r=30", "-frames:v", "8",
                                      "-c:v", encoder, "-f", "null", "-"], check=check, progress=lambda _: None,
                                     timeout=30)
                        result["state"] = "verified"
                    except RuntimeError as error:
                        result.update(state="failed", error=str(error))
                records.append(result)
        return {"schema_version": 1, "build": self.command(["-version"], check=check, timeout=15),
                "encoders": records, "export_containers": list(CONTAINERS)}


def number(value):
    try:
        return float(Fraction(str(value)))
    except (ValueError, ZeroDivisionError):
        return None


def video_stream(data, index=None):
    stream = next((s for s in data["streams"] if s["codec_type"] == "video" and
                   not s.get("disposition", {}).get("attached_pic") and index in (None, s["index"])), None)
    if stream is None:
        raise ValueError("No usable video track matches the selection")
    return stream


def first_frame(path, index, check):
    with av.open(str(path), options={"protocol_whitelist": "file"}) as container:
        stream = container.streams[index]
        if stream.width * stream.height > 100_000_000:
            raise ValueError("Video exceeds the supported decoded frame size")
        health = DecodeHealth()
        stream.codec_context.thread_count = 2
        with_frame = health.frames(container, stream, check)
        try:
            for frame in with_frame:
                if (pts := timestamp(frame)) is not None:
                    return pts, frame.rotation, max((c.bits for c in frame.format.components), default=0)
        finally:
            with_frame.close()
        raise ValueError(f"Could not decode a timestamped frame in video track {index}: "
                         f"{health.terminal_error or str(health.errors) + ' damaged packets'}")


def inspect(backend, path, index, check):
    data = backend.probe(path, "-show_streams", "-show_format", check=check)
    stream = video_stream(data, index)
    if stream.get("width", 0) * stream.get("height", 0) > 100_000_000:
        raise ValueError("Video exceeds the supported decoded frame size")
    try:
        origin, rotation, depth = first_frame(path, stream["index"], check)
        decode = {"state": "first_frame_verified", "origin_s": origin / SECOND}
    except (ValueError, av.FFmpegError) as error:
        origin, rotation, depth = None, 0, 0
        decode = {"state": "decode_failed", "error": str(error)}
    frames = backend.probe(path, "-select_streams", str(stream["index"]), "-read_intervals", "%+#24",
                           "-show_frames", "-show_entries", "frame=side_data_list:frame_side_data", check=check)
    side = {entry.get("side_data_type", ""): entry for frame in frames.get("frames", [])[:8]
            for entry in frame.get("side_data_list", [])}
    side.update({entry.get("side_data_type", ""): entry for entry in stream.get("side_data_list", [])})
    depth = depth or int(stream.get("bits_per_raw_sample", 0) or 0)
    length = number(stream.get("duration"))
    format_duration = number(data["format"].get("duration"))
    file_origin = number(data["format"].get("start_time")) or 0.
    if length is None and format_duration is not None:
        length = format_duration - ((origin or 0) / SECOND - file_origin)
    return {"schema_version": 1, "path": str(path.resolve()), "decode": decode, "video_stream": stream["index"],
            "duration_s": length, "container_origin_s": file_origin, "streams": data["streams"],
            "container": data["format"], "video": {"rotation": rotation, "bit_depth": depth,
            "hdr": HDR_TRANSFERS.get(stream.get("color_transfer")), "side_data": side,
            "color": {key: stream.get(key) for key in COLOR_OPTIONS}}}
