"""Export bounded, ordered frames only from an already selected context."""
from contextlib import closing
from fractions import Fraction
from math import isfinite
from pathlib import Path
from tempfile import TemporaryDirectory

import av

from stage0 import atomic_json
from .engine import assert_unchanged, identify
from .media import DecodeHealth, SECOND, timestamp


def extract(report, candidate_id, source, target, max_frames, max_edge, check):
    if report.get("handoff_version") != 1:
        raise ValueError("A Stage 2A candidate report with handoff version 1 is required")
    candidate = next((c for c in report["candidates"] if c["id"] == candidate_id), None)
    if candidate is None:
        raise ValueError("Candidate ID is missing from the report")
    start, finish = candidate["context_start_s"], candidate["context_end_s"]
    duration = report["media"]["duration_s"]
    if (not all(isfinite(x) for x in (start, finish, duration)) or
            not (0 <= start < finish <= duration and finish - start <= 12.001
                 and 1 <= max_frames <= 24 and 128 <= max_edge <= 768)):
        raise ValueError("Invalid or unbounded frame extraction request")
    if target.exists():
        raise ValueError("Use a new output directory for frame extraction")
    sha, state = identify(source, check)
    if sha != report["source_sha256"]:
        raise ValueError("Source contents differ from the analysis")
    origin = report["media"]["origin_us"]
    low, high = round(start * SECOND), round(finish * SECOND)
    step = (high - low) / max_frames
    health = DecodeHealth()
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=target.parent) as temporary:
        staging = Path(temporary) / "frames"
        staging.mkdir()
        frames = []
        with av.open(str(source)) as video:
            stream_index = report["media"]["video_stream"]
            stream = next((stream for stream in video.streams.video if stream.index == stream_index), None)
            if stream is None:
                raise ValueError("The analyzed video stream is missing")
            ticks = Fraction(origin + low, SECOND) / stream.time_base
            # Beginning of the first GOP is already a valid decode position.
            if low > 0:
                video.seek(int(ticks), stream=stream, backward=True)
            scale = av.video.reformatter.VideoReformatter()
            last = low - 1
            next_time = low
            with closing(health.frames(video, stream, check)) as decoded:
                for frame in decoded:
                    check()
                    absolute = timestamp(frame)
                    if absolute is None:
                        continue
                    time = absolute - origin
                    if time >= high:
                        break
                    if time < next_time or time <= last:
                        continue
                    ratio = min(1., max_edge / max(frame.width, frame.height))
                    rgb = scale.reformat(frame, width=max(1, round(frame.width * ratio)),
                                         height=max(1, round(frame.height * ratio)), format="rgb24")
                    name = f"frame-{len(frames) + 1:02}.jpg"
                    rgb.to_image().save(staging / name, quality=88)
                    frames.append({"file": name, "timestamp_s": time / SECOND,
                                   "source_pts": frame.pts, "source_time_base": str(frame.time_base)})
                    last = time
                    next_time = low + (int((time - low) / step) + 1) * step
                    if len(frames) == max_frames:
                        break
        if not frames:
            raise ValueError(f"No readable frames within candidate context: {health.terminal_error or source}")
        assert_unchanged(source, state)
        check()
        result = {
            "schema_version": 1, "source_sha256": sha, "candidate": candidate,
            "model": report["model"], "frames": frames,
            "partial": bool(health.errors or health.terminal_error),
        }
        atomic_json(staging / "manifest.json", result)
        staging.rename(target)
    return result
