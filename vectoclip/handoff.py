"""Export bounded, ordered frames only from an already selected context."""
from contextlib import closing
from fractions import Fraction
from math import isfinite
from pathlib import Path
from tempfile import TemporaryDirectory

import av

from stage0 import atomic_json, digest
from .engine import assert_unchanged, identify
from .media import DecodeHealth, SECOND, timestamp
from .storage import key


def frame_deadlines(candidate, low, high, count, adaptive):
    if not adaptive:
        return [low + (high - low) * i / count for i in range(count)]
    core_start = max(low, round(candidate["start_s"] * SECOND))
    core_end = min(high, round(candidate["end_s"] * SECOND))
    if core_end <= core_start or count < 4:
        return frame_deadlines(candidate, low, high, count, False)
    sides = [(a, b) for a, b in ((low, core_start), (core_end, high)) if b > a]
    side_count = max(1, count // 6)
    core_count = count - len(sides) * side_count
    regions = [(start, end, side_count) for start, end in sides]
    regions.append((core_start, core_end, core_count))
    return sorted(start + (end - start) * (i + .5) / size
                  for start, end, size in regions for i in range(size))


def extract(report, candidate_id, source, target, max_frames, max_edge, check, *,
            identified=None, adaptive=False):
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
    sha, state = identified if identified is not None else identify(source, check)
    if sha != report["source_sha256"]:
        raise ValueError("Source contents differ from the analysis")
    assert_unchanged(source, state)
    origin = report["media"]["origin_us"]
    low, high = round(start * SECOND), round(finish * SECOND)
    if high <= low:
        raise ValueError("Frame context is shorter than one timestamp tick")
    targets = iter(frame_deadlines(candidate, low, high, max_frames, adaptive))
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
            next_time = next(targets, None)
            with closing(health.frames(video, stream, check)) as decoded:
                for frame in decoded:
                    check()
                    absolute = timestamp(frame)
                    if absolute is None:
                        continue
                    time = absolute - origin
                    if next_time is None or time >= high:
                        break
                    if time < next_time or time <= last:
                        continue
                    ratio = min(1., max_edge / max(frame.width, frame.height))
                    rgb = scale.reformat(frame, width=max(1, round(frame.width * ratio)),
                                         height=max(1, round(frame.height * ratio)), format="rgb24")
                    name = f"frame-{len(frames) + 1:02}.jpg"
                    rgb.to_image().save(staging / name, quality=88)
                    row = {"file": name, "timestamp_s": time / SECOND,
                           "source_pts": frame.pts, "source_time_base": str(frame.time_base)}
                    if identified is not None:
                        row["sha256"] = digest(staging / name)
                    frames.append(row)
                    last = time
                    while next_time is not None and next_time <= time:
                        next_time = next(targets, None)
        if not frames:
            raise ValueError(f"No readable frames within candidate context: {health.terminal_error or source}")
        assert_unchanged(source, state)
        check()
        result = {
            "schema_version": 1, "source_sha256": sha, "candidate": candidate,
            "model": report["model"], "frames": frames,
            "partial": bool(health.errors or health.terminal_error),
        }
        if identified is not None:
            result["manifest_sha256"] = key(result)
        atomic_json(staging / "manifest.json", result)
        staging.rename(target)
    return result
