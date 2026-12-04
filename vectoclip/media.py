"""Stream probing, timestamped video sampling and resumable visual analysis."""
from base64 import b64decode, b64encode
from contextlib import closing
from dataclasses import dataclass
from fractions import Fraction
import json
from time import perf_counter

import av
import numpy as np
from .imaging import HLG, PQ, analysis_frame
from .storage import CacheError, json_string, key, pack, read_checkpoint
from .temporal import is_cut, motion_features, sampling_gap

SECOND = 1_000_000
THUMB_SHAPE = (27, 48)


@dataclass
class DecodeHealth:
    errors: int = 0
    bad_timestamps: int = 0
    decode_s: float = 0
    terminal_error: str | None = None

    def frames(self, container, stream, check):
        packets = iter(container.demux(stream))
        while True:
            check()
            start = perf_counter()
            try:
                packet = next(packets, None)
            except av.FFmpegError as error:
                self.terminal_error = str(error)
                break
            if packet is None:
                break
            # Ogg Theora can signal a repeated picture with an empty timed packet.
            # Keep the next real frame's timestamp and let the display hold the previous frame.
            if stream.codec_context.name == "theora" and not packet.size and packet.pts is not None:
                continue
            try:
                frames = packet.decode()
            except av.error.InvalidDataError as error:
                self.errors += 1
                if self.errors >= 100:
                    self.terminal_error = str(error)
                    break
                continue
            except av.FFmpegError as error:
                self.terminal_error = str(error)
                break
            finally:
                self.decode_s += perf_counter() - start
            yield from frames


def timestamp(frame):
    if frame.pts is None or frame.time_base is None:
        return None
    return round(frame.pts * frame.time_base * SECOND)


def probe(path, stream_index):
    with av.open(str(path), options={"protocol_whitelist": "file"}) as container:
        streams = [s for s in container.streams.video
                   if not s.disposition & s.disposition.attached_pic]
        stream = next((s for s in streams if stream_index in (None, s.index)), None)
        if stream is None:
            raise ValueError("No usable video stream matches the selection")
        if stream.width * stream.height > 100_000_000:
            raise ValueError("Video exceeds the supported decoded frame size")
        audio = next(iter(container.streams.audio), None)
        return {
            "video_stream": stream.index, "codec": stream.codec_context.name,
            "width": stream.width, "height": stream.height,
            "stream_time_base": str(stream.time_base),
            "declared_duration_us": (round(stream.duration * stream.time_base * SECOND)
                                     if stream.duration and stream.time_base else container.duration),
            "audio_stream": audio.index if audio is not None else None,
        }


def analysis_transform(path, index, check):
    # Keep existing SDR cache identities. Only rotated or HDR media need a new visual job.
    health = DecodeHealth()
    with closing(frames_after(path, index, None, health, check)) as frames:
        frame, _ = next(frames, (None, None))
        if frame is not None and (frame.rotation or frame.color_trc in (PQ, HLG)):
            return {"version": 1, "rotation": frame.rotation, "transfer": frame.color_trc}
    return None


def frames_after(path, index, previous, health, check):
    # Demux seeks in stream ticks. Require the saved frame to appear on the
    # preroll path before trusting the following timestamps.
    for seek in ((True, False) if previous is not None else (False,)):
        with av.open(str(path), options={"protocol_whitelist": "file"}) as container:
            stream = container.streams[index]
            stream.thread_type = "SLICE"
            stream.codec_context.thread_count = 2
            if seek:
                try:
                    offset = int(Fraction(previous, SECOND) / stream.time_base)
                    container.seek(max(0, offset), stream=stream, backward=True)
                except (av.FFmpegError, ValueError):
                    continue
            seen = previous is None
            with closing(health.frames(container, stream, check)) as decoded:
                for frame in decoded:
                    check()
                    time = timestamp(frame)
                    if not seen:
                        if time is None or time < previous:
                            continue
                        if time == previous:
                            seen = True
                            continue
                        if seek:
                            break
                        raise CacheError("Saved frame timestamp is missing from the source")
                    yield frame, time
                if seen:
                    return
    raise CacheError("Unable to recover saved video position")


def analyze_video(connection, job_id, path, media, config, provider, check, report, raw_state):
    bad_state = "Invalid video checkpoint"
    if raw_state is None:
        state = {
            "origin": None, "last": None, "tail": 0, "scene": 0, "last_sample": None,
            "thumb": None, "samples": 0, "frames": 0, "errors": 0, "bad_timestamps": 0,
            "decode_s": 0., "sampling_s": 0., "preprocess_s": 0., "inference_s": 0.,
        }
        previous_thumb = None
    else:
        try:
            state = read_checkpoint(raw_state)
            previous_thumb = np.frombuffer(b64decode(state["thumb"], validate=True),
                                           dtype=np.uint8).reshape(THUMB_SHAPE).astype(np.int16)
        except (TypeError, ValueError, KeyError) as error:
            raise CacheError(bad_state) from error
    health = DecodeHealth(state["errors"], state["bad_timestamps"], state["decode_s"])
    thumb_scaler = av.video.reformatter.VideoReformatter()
    image_scaler = av.video.reformatter.VideoReformatter()
    images, rows = [], []
    dimension = provider.signature["dimension"]
    checkpoint_storage_s = 0.

    def checkpoint():
        nonlocal checkpoint_storage_s
        check()
        if images:
            vectors, pre, infer = provider.images(images)
            state["preprocess_s"] += pre
            state["inference_s"] += infer
            samples = [(*row, *pack(vector, dimension))
                       for row, vector in zip(rows, vectors, strict=True)]
        else:
            samples = []
        state["thumb"] = b64encode(previous_thumb.astype(np.uint8).tobytes()).decode()
        state.update(errors=health.errors, bad_timestamps=health.bad_timestamps,
                     decode_s=health.decode_s)
        state["samples"] += len(samples)
        storage_start = perf_counter()
        with connection:
            connection.executemany("INSERT INTO frames VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", samples)
            connection.executemany("INSERT OR IGNORE INTO scenes VALUES (?, ?)",
                                   ((job_id, row[4]) for row in samples))
            connection.execute(
                """UPDATE jobs SET checkpoint=?, video_execution=COALESCE(?, video_execution)
                   WHERE id=?""",
                (json_string(dict(state, integrity=key(state))),
                 json_string(provider.evidence()) if samples else None, job_id))
        checkpoint_storage_s += perf_counter() - storage_start
        images.clear()
        rows.clear()
        report("video", state["last"] - state["origin"], media["declared_duration_us"],
               samples=state["samples"])

    if state["last"] is not None:
        report("resume", state["last"] - state["origin"], media["declared_duration_us"],
               samples=state["samples"])
    with closing(frames_after(path, media["video_stream"], state["last"], health, check)) as frames:
        for frame, absolute in frames:
            if absolute is None or (state["last"] is not None and absolute <= state["last"]):
                health.bad_timestamps += 1
                continue
            start = perf_counter()
            if state["origin"] is None:
                state["origin"] = absolute
            time = absolute - state["origin"]
            tail = (round(frame.duration * frame.time_base * SECOND) if frame.duration else
                    absolute - state["last"] if state["last"] is not None else 0)
            state.update(last=absolute, tail=tail or state["tail"] or 1, frames=state["frames"] + 1)
            height, width = THUMB_SHAPE
            thumb = thumb_scaler.reformat(
                frame, width=width, height=height, format="gray").to_ndarray().astype(np.int16)
            delta, motion, camera = motion_features(previous_thumb, thumb)
            previous_thumb = thumb
            cut = is_cut(delta, motion, time - state["scene"], config["cut_threshold"])
            if cut:
                state["scene"] = time
            gap = sampling_gap(config, motion, delta)
            if cut or state["last_sample"] is None or time - state["last_sample"] >= gap:
                images.append(analysis_frame(frame, config["max_edge"], image_scaler))
                rows.append((job_id, time, frame.pts, str(frame.time_base), state["scene"],
                             delta, motion if not cut else 0., camera))
                state["last_sample"] = time
            state["sampling_s"] += perf_counter() - start
            if len(images) >= config["batch"]:
                checkpoint()
    if state["last"] is None:
        raise ValueError(f"No video frames decoded with usable timestamps: {health.terminal_error or path}")
    checkpoint()
    duration = state["last"] - state["origin"] + state["tail"]
    declared = media["declared_duration_us"]
    partial = bool(health.errors or health.bad_timestamps or health.terminal_error
                   or (declared and duration + max(1_000_000, declared // 50) < declared))
    media.update(origin_us=state["origin"], partial=partial,
                 decode_errors=health.errors, invalid_timestamps=health.bad_timestamps,
                 decode_failure=health.terminal_error)
    evidence = provider.evidence()
    if not evidence.get("executed_this_run", True):
        evidence = json.loads(connection.execute(
            "SELECT video_execution FROM jobs WHERE id=?", (job_id,)).fetchone()[0] or "{}")
    with connection:
        connection.execute("UPDATE jobs SET video_done=1, duration=?, media=?, video_execution=? WHERE id=?",
                           (duration, json_string(media), json_string(evidence), job_id))
    return checkpoint_storage_s
