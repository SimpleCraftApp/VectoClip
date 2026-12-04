"""On-demand preview files that never become export inputs."""
from contextlib import closing
from fractions import Fraction
from math import isfinite
import json
import os
from pathlib import Path
import tempfile

import av

from stage0 import atomic_json
from .engine import assert_unchanged, identify
from .export_media import interval, run_precise, select_tracks, space
from .export_queue import DEFAULT_PROFILE, no_replace
from .imaging import analysis_frame
from .media import DecodeHealth, SECOND, timestamp
from .media_backend import inspect
from .storage import key, writer_lock


def usage(root):
    total, files = 0, 0
    root = Path(root)
    if root.is_file():
        return {"path": str(root), "bytes": root.stat().st_size, "files": 1}
    for parent, directories, names in os.walk(root):
        directories[:] = [name for name in directories if not (Path(parent, name).is_symlink()
                                                               or Path(parent, name).is_junction())]
        for name in names:
            item = Path(parent, name)
            try:
                if not item.is_symlink() and item.is_file():
                    total += item.stat().st_size
                    files += 1
            except FileNotFoundError:
                continue
    return {"path": str(root), "bytes": total, "files": files}


def frame_at(path, index, absolute, check):
    for seek in (True, False):
        with av.open(str(path), options={"protocol_whitelist": "file"}) as container:
            stream = container.streams[index]
            stream.codec_context.thread_count = 2
            seek = seek and absolute - 5 * SECOND > (container.start_time or 0)
            if seek:
                try:
                    container.seek(int(Fraction(absolute - 5 * SECOND, SECOND) / stream.time_base),
                                   stream=stream, backward=True)
                except av.FFmpegError:
                    continue
            with closing(DecodeHealth().frames(container, stream, check)) as frames:
                for frame in frames:
                    value = timestamp(frame)
                    if value is None:
                        continue
                    if seek and value > absolute:
                        break
                    seek = False
                    if value >= absolute:
                        return frame, value
    raise ValueError("There is no readable video frame at or after this time")


def thumbnail(source, index, requested, edge, root, cap, check, *, identified=None, origin=None):
    if not isfinite(requested) or requested < 0 or not 128 <= edge <= 1024:
        raise ValueError("Choose a nonnegative preview time and edge from 128 through 1024")
    root.mkdir(parents=True, exist_ok=True)
    sha, stamp = identified if identified is not None else identify(source, check)
    with av.open(str(source), options={"protocol_whitelist": "file"}) as container:
        video = next((s for s in container.streams.video if index in (None, s.index)
                      and not s.disposition & s.disposition.attached_pic), None)
        if video is None or video.width * video.height > 100_000_000:
            raise ValueError("No supported video track found for the preview")
        index = video.index
    if origin is None:
        _, origin = frame_at(source, index, -10**19, check)
    with writer_lock(root / ".vectoclip-preview.lock"):
        frame, actual = frame_at(source, index, origin + round(requested * SECOND), check)
        path = root / (key([1, sha, index, actual, edge]) + ".jpg")
        if not path.is_file():
            space(root, 2 * 1048576)
            with tempfile.NamedTemporaryFile(dir=root, suffix=".jpg", delete=False) as handle:
                temporary = Path(handle.name)
            try:
                analysis_frame(frame, edge, av.video.reformatter.VideoReformatter()).save(temporary, quality=87)
                if usage(root)["bytes"] > cap:
                    raise ValueError("Thumbnail storage limit reached. Choose a larger limit or location")
                assert_unchanged(source, stamp)
                check()
                no_replace(temporary, path)
            finally:
                temporary.unlink(missing_ok=True)
    return {"schema_version": 1, "path": str(path), "source_sha256": sha, "video_stream": index,
            "requested_s": requested, "actual_s": (actual - origin) / SECOND}


def proxy(backend, source, index, start, end, edge, root, cap, check, progress):
    if not 128 <= edge <= 1080:
        raise ValueError("Choose a proxy edge from 128 through 1080")
    sha, stamp = identify(source, check)
    info = inspect(backend, source, index, check)
    if end is None and info["duration_s"] is None:
        raise ValueError("Provide an end time for a source with unknown duration")
    start, end = interval(start, end if end is not None else info["duration_s"], info["duration_s"])
    root.mkdir(parents=True, exist_ok=True)
    audio = select_tracks(info, "audio", "default")
    estimate = int((end - start) * 350_000) + 2 * 1048576
    options = dict(DEFAULT_PROFILE, max_edge=edge, bitrate_kbps=2000, audio_kbps=128, color="sdr")
    name = key([1, sha, info["video_stream"], start, end, edge])
    result, path = root / (name + ".json"), root / (name + ".mp4")
    with writer_lock(root / ".vectoclip-preview.lock"):
        if path.is_file() and result.is_file():
            data = json.loads(result.read_text(encoding="utf-8"))
            if identify(path, check)[0] == data["proxy_sha256"]:
                return data
            raise ValueError("The cached proxy has changed. Choose another proxy location")
        if path.exists() or result.exists():
            raise ValueError("A proxy or its manifest exists without its counterpart. Choose another proxy location")
        if usage(root)["bytes"] + estimate > cap:
            raise ValueError("Proxy storage limit would be exceeded")
        space(root, estimate)
        with tempfile.NamedTemporaryFile(dir=root, suffix=".mp4", delete=False) as handle:
            temporary = Path(handle.name)
        try:
            rendered = run_precise(backend, source, info, start, end, audio, temporary, options, check, progress)
            if usage(root)["bytes"] > cap:
                raise ValueError("Encoded proxy exceeded the configured storage limit")
            assert_unchanged(source, stamp)
            proxy_hash, _ = identify(temporary, check)
            mapping = {"source_first_s": rendered["actual_source_frames_s"][0],
                       "proxy_first_s": rendered["validation"]["video"]["first_s"], "scale": 1.}
            document = {"schema_version": 1, "source_sha256": sha, "proxy_sha256": proxy_hash,
                        "video_stream": info["video_stream"], "path": str(path),
                        "requested_s": [start, end], "duration_s": rendered["validation"]["duration_s"],
                        "mapping": mapping}
            no_replace(temporary, path)
            try:
                atomic_json(result, document)
            except Exception:
                path.unlink(missing_ok=True)
                raise
            return document
        finally:
            temporary.unlink(missing_ok=True)
