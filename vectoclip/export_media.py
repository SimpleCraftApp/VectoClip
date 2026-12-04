"""Stream-copy and timestamp-accurate export with independently checked output."""
from contextlib import closing
from fractions import Fraction
from hashlib import sha256
from math import ceil, isclose, isfinite
from pathlib import Path
import shutil

import av

from .media import DecodeHealth, SECOND, timestamp
from .media_backend import COLOR_OPTIONS, CONTAINERS, ENCODERS, inspect, number, video_stream


def interval(start, end, duration=None):
    if (not isfinite(start) or not isfinite(end) or not 0 <= start < end or
            (duration is not None and end > duration + .002) or round(end * SECOND) <= round(start * SECOND)):
        raise ValueError("Choose a valid start and end within the video")
    return round(start, 6), round(end, 6)


def space(path, needed):
    path.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(path).free < needed:
        raise ValueError(f"Insufficient workspace in {path}. Estimate requires {ceil(needed / 1048576)} MiB free")


def local_input(source):
    return ["-protocol_whitelist", "file", "-threads", "2", "-i", source]


def select_tracks(info, kind, chosen):
    tracks = {item["index"]: item for item in info["streams"] if item["codec_type"] == kind}
    if chosen == "default":
        item = next((s for s in tracks.values() if s.get("disposition", {}).get("default")), None)
        return [item or next(iter(tracks.values()))] if tracks else []
    if chosen == "all":
        return list(tracks.values())
    if chosen == "none":
        return []
    if (not isinstance(chosen, list) or len(chosen) != len(set(chosen))
            or not all(isinstance(index, int) and index in tracks for index in chosen)):
        raise ValueError(f"Choose valid, unique {kind} track numbers from media-probe")
    return [tracks[index] for index in chosen]


def stream_clock(path, index, absolute_begin, absolute_end, check, *, keys=False, _seek=True):
    """Project time uses the first display frame, while seeking uses original stream ticks."""
    retry = False
    with av.open(str(path), options={"protocol_whitelist": "file"}) as container:
        stream = container.streams[index]
        stream.codec_context.thread_count = 2
        # A backward MPEG-TS index can still return the next GOP. Leave preroll,
        # and start at the first packet when the requested time is near the origin.
        preroll = absolute_begin - 5
        ticks = int(Fraction(round(preroll * SECOND), SECOND) / stream.time_base)
        seek = _seek and preroll > (container.start_time or 0) / SECOND
        if seek:
            try:
                container.seek(ticks, stream=stream, backward=True)
            except av.FFmpegError:
                retry = True
        if not retry:
            result = read_clock(container, stream, absolute_begin, absolute_end, check, keys, seek)
            if result is not None and (not seek or result[0] is not None):
                return result
    return stream_clock(path, index, absolute_begin, absolute_end, check, keys=keys, _seek=False)


def read_clock(container, stream, begin, end, check, keys, need_preroll):
    first, last, final, count = None, None, None, 0
    if keys:
        key_dts = None
        for packet in container.demux(stream):
            check()
            if not packet.is_keyframe or packet.pts is None:
                continue
            value = float(packet.pts * packet.time_base)
            if value <= begin + .000001:
                first = value
                key_dts = float(packet.dts * packet.time_base) if packet.dts is not None else value
            if value >= end - .000001:
                return first, value, key_dts
        return first, None, key_dts
    health = DecodeHealth()
    with closing(health.frames(container, stream, check)) as frames:
        for frame in frames:
            current = timestamp(frame)
            if current is None:
                continue
            value = current / SECOND
            if need_preroll and value > begin + .0000005:
                return None
            need_preroll = False
            if value >= end - .0000005:
                final = value
                break
            if value >= begin - .0000005:
                first = value if first is None else first
                last = value
                count += 1
                final = value + ((frame.duration or 0) * float(frame.time_base))
    return first, last, final, count


def decoded(path, check):
    with av.open(str(path), options={"protocol_whitelist": "file"}) as container:
        video = next(iter(container.streams.video), None)
        if video is None or video.width * video.height > 100_000_000:
            raise ValueError("Output has no usable video track")
        audio = list(container.streams.audio)
        tracks = {stream.index: {"type": stream.type, "codec": stream.codec_context.name, "frames": 0,
                                 "first_s": None, "end_s": None} for stream in [video, *audio]}
        for stream in [video, *audio]:
            stream.codec_context.thread_count = 2
        last_time = {}
        first_hash = None
        for packet in container.demux(video, *audio):
            check()
            row = tracks[packet.stream.index]
            if row["codec"] == "theora" and not packet.size and packet.pts is not None:
                continue
            for frame in packet.decode():
                absolute = timestamp(frame)
                if absolute is None:
                    raise ValueError("Output has a missing decoded timestamp")
                seconds = absolute / SECOND
                if seconds <= last_time.get(packet.stream.index, -float("inf")):
                    raise ValueError("Output has non-increasing decoded timestamps")
                last_time[packet.stream.index] = seconds
                duration = (frame.samples / frame.sample_rate if row["type"] == "audio" else
                            (frame.duration or 0) * float(frame.time_base))
                if row["frames"] == 0:
                    row["first_s"] = seconds
                    if row["type"] == "video":
                        first_hash = frame_hash(frame)
                row["frames"] += 1
                row.update(last_s=seconds, end_s=seconds + duration)
        if any(row["frames"] == 0 for row in tracks.values()):
            raise ValueError("Output contains an empty video or audio track")
        visual = tracks[video.index]
        return {"video": visual, "audio": [tracks[track.index] for track in audio],
                "duration_s": visual["end_s"] - visual["first_s"], "first_video_hash": first_hash,
                "bytes": path.stat().st_size}


def frame_hash(frame):
    return sha256(frame.to_ndarray(format="rgb48le").tobytes()).hexdigest()


def first_hash_at(path, index, point, check):
    with av.open(str(path), options={"protocol_whitelist": "file"}) as container:
        stream = container.streams[index]
        if point - 5 > (container.start_time or 0) / SECOND:
            try:
                container.seek(int(Fraction(round((point - 5) * SECOND), SECOND) / stream.time_base),
                               stream=stream, backward=True)
            except av.FFmpegError:
                return None
        with closing(DecodeHealth().frames(container, stream, check)) as frames:
            for frame in frames:
                when = timestamp(frame)
                if when is None:
                    continue
                if when >= round(point * SECOND):
                    return frame_hash(frame) if when == round(point * SECOND) else None


def coordinates(info, begin, end):
    origin = info["decode"].get("origin_s")
    if origin is None:
        raise ValueError(info["decode"]["error"])
    return origin, origin + begin, origin + end


def color_flags(color):
    return [item for key, flag in COLOR_OPTIONS.items()
            for item in ([flag, color[key]] if color.get(key) not in (None, "unknown", "unspecified", "reserved") else [])]


def output_color(profile, info):
    if info["video"]["hdr"] and profile["color"] == "sdr":
        return dict(color_primaries="bt709", color_space="bt709", color_transfer="bt709", color_range="tv")
    return info["video"]["color"]


def color_filter(color):
    params = {"color_primaries": "color_primaries", "color_space": "colorspace",
              "color_transfer": "color_trc", "color_range": "range"}
    values = {"tv": "limited", "pc": "full"}
    known = [f"{params[key]}={values.get(tag, tag)}" for key, tag in color.items()
             if tag not in (None, "unknown", "unspecified", "reserved")]
    return "setparams=" + ":".join(known) if known else None


def static_hdr(side):
    return {kind: {key: Fraction(value) for key, value in entry.items() if key != "side_data_type"}
            for kind, entry in side.items() if kind in ("Mastering display metadata", "Content light level metadata")}


def x265_hdr(side):
    flags = []
    master = side.get("Mastering display metadata")
    if master:
        points = "".join(f"{c.upper()}({round(Fraction(master[k+'_x'])*50000)},{round(Fraction(master[k+'_y'])*50000)})"
                         for c, k in (("g", "green"), ("b", "blue"), ("r", "red"), ("wp", "white_point")))
        points += f"L({round(Fraction(master['max_luminance'])*10000)},{round(Fraction(master['min_luminance'])*10000)})"
        flags.append("master-display=" + points)
    light = side.get("Content light level metadata")
    if light:
        flags.append(f"max-cll={light['max_content']},{light['max_average']}")
    return flags


def codec_flags(profile, info, suffix, audio, *, intermediate=False):
    provider, codec = profile["provider"], profile["codec"]
    video = info["video"]
    color = output_color(profile, info)
    hdr = video["hdr"] and profile["color"] == "preserve"
    depth = video["bit_depth"] > 8 and profile["color"] == "preserve"
    side = video["side_data"]
    if (hdr or depth) and codec == "h264" and provider != "cpu" and not intermediate:
        raise ValueError("Use a 10-bit HEVC/AV1 profile or explicitly convert HDR to SDR")
    if intermediate:
        pixel = "yuv420p10le" if depth else "yuv420p"
        return ["-c:v", "ffv1", "-pix_fmt", pixel, "-c:a", "pcm_s24le", *color_flags(color)]
    encoder = ENCODERS[provider][codec]
    pixel = ("p010le" if provider != "cpu" else "yuv420p10le") if depth else "yuv420p"
    if provider in ("amf", "qsv") and not depth:
        pixel = "nv12"
    flags = ["-c:v", encoder, "-pix_fmt", pixel]
    if profile["bitrate_kbps"]:
        flags += ["-b:v", f"{profile['bitrate_kbps']}k"]
        if provider == "amf":
            flags += ["-rc", "vbr_peak"]
    elif provider == "cpu":
        flags += ["-crf", profile["quality"]]
    elif provider == "amf":
        quantizer = profile["quality"] * (4 if codec == "av1" else 1)
        flags += ["-rc", "cqp", "-qp_i", quantizer, "-qp_p", quantizer]
    elif provider == "nvenc":
        flags += ["-rc", "vbr", "-cq", profile["quality"], "-b:v", "0"]
    else:
        flags += ["-global_quality", profile["quality"]]
    if encoder == "libx264":
        flags += ["-preset", "fast"]
    if encoder == "libx265":
        vui = {"color_primaries": "colorprim", "color_space": "colormatrix", "color_transfer": "transfer"}
        params = ["pools=4", "frame-threads=2", "log-level=error", *(x265_hdr(side) if hdr else []),
                  *(f"{flag}={color[key]}" for key, flag in vui.items()
                    if color.get(key) not in (None, "unknown", "unspecified", "reserved"))]
        flags += ["-preset", "fast", "-x265-params", ":".join(params)]
    if encoder == "libsvtav1":
        flags += ["-preset", "8", "-svtav1-params", "lp=4"]
    audio_encoder = "libopus" if suffix == ".webm" else "aac"
    # FFmpeg 9.1's default AAC coder can loop on high-bitrate mono frames
    # containing a cut across silence. Keep the requested bitrate.
    mono_flags = [flag for i, track in enumerate(audio) if track.get("channels") == 1
                  and audio_encoder == "aac" and profile["audio_kbps"] >= 192
                  for flag in (f"-aac_coder:a:{i}", "fast")]
    return [*flags, *color_flags(color), "-c:a", audio_encoder, "-b:a", f"{profile['audio_kbps']}k", *mono_flags]


def geometry(profile, info):
    stream = video_stream(info, info["video_stream"])
    w, h = stream["width"], stream["height"]
    if info["video"]["rotation"] % 180:
        w, h = h, w
    limit = profile["max_edge"] or max(w, h)
    ratio = min(1., limit / max(w, h))
    return max(2, round(w * ratio / 2) * 2), max(2, round(h * ratio / 2) * 2)


def source_filters(profile, info, start, end, audio, *, montage=False):
    video = info["video_stream"]
    trim = f"start={start:.6f}:end={end:.6f}"
    transforms = [f"trim={trim}", f"setpts=PTS-({start:.6f})/TB"]
    if info["video"]["hdr"] and profile["color"] == "sdr":
        transforms += ["zscale=t=linear:npl=203", "format=gbrpf32le", "zscale=p=bt709",
                       "tonemap=tonemap=mobius:desat=2", "zscale=t=bt709:m=bt709:r=limited",
                       "format=yuv420p"]
    w, h = geometry(profile, info)
    transforms += [f"scale={w}:{h}:flags=lanczos"]
    tags = color_filter(output_color(profile, info))
    if tags:
        transforms.append(tags)
    graph = [f"[0:{video}]{','.join(transforms)}[picture]"]
    for i, stream in enumerate(audio):
        chain = f"atrim={trim},asetpts=PTS-({start:.6f})/TB"
        if montage:
            chain += f",aresample=async=1:first_pts=0,apad,atrim=duration={end-start:.6f}"
        graph.append(f"[0:{stream['index']}]{chain}[audio{i}]")
    maps = ["-map", "[picture]"]
    for i, stream in enumerate(audio):
        maps += ["-map", f"[audio{i}]"]
        language = stream.get("tags", {}).get("language")
        if language:
            maps += [f"-metadata:s:a:{i}", "language=" + language]
    return ["-filter_complex_threads", "2", "-filter_complex", ";".join(graph), *maps]


def check_color(source, output, profile, mode):
    a, b = source["video"], output["video"]
    expected = a["color"]
    if a["hdr"] and mode == "precise" and profile["color"] == "sdr":
        expected = dict(color_primaries="bt709", color_space="bt709", color_transfer="bt709", color_range="tv")
    if any(value not in (None, "unknown", "unspecified", "reserved") and b["color"].get(key) != value
           for key, value in expected.items()):
        raise ValueError("Output altered the source or requested color tags")
    if mode == "quick" and b["rotation"] % 360 != a["rotation"] % 360:
        raise ValueError("This container did not preserve the source rotation")
    if mode == "quick" or profile["color"] != "sdr":
        if b["bit_depth"] < a["bit_depth"] or (a["hdr"] and
                (b["hdr"] != a["hdr"] or static_hdr(a["side_data"]) != static_hdr(b["side_data"]))):
            raise ValueError("Output did not preserve source bit depth or static HDR metadata")


def check_aspect(source, output, mode):
    original, exported = video_stream(source, source["video_stream"]), video_stream(output)

    def aspect(stream):
        sar = number(stream.get("sample_aspect_ratio", "").replace(":", "/")) or 1.
        return stream["width"] / stream["height"] * sar

    expected = aspect(original)
    if mode == "precise" and source["video"]["rotation"] % 180:
        expected = 1 / expected
    if not isclose(expected, aspect(exported), rel_tol=.005):
        raise ValueError("The output did not preserve the display aspect ratio")


def run_quick(backend, source, info, start, end, audio, subtitles, target, profile, check, progress):
    origin, begin, stop = coordinates(info, start, end)
    index = info["video_stream"]
    key_start, key_end, key_dts = stream_clock(source, index, begin, stop, check, keys=True)
    if key_start is None:
        raise ValueError("No indexed keyframe before the cut. Try precise export")
    if key_end is None:
        _, _, last, _ = stream_clock(source, index, key_start, float("inf"), check)
        key_end = last
    if key_end is None or key_end <= key_start:
        raise ValueError("No usable timestamp range for stream copy")
    selection = [item for track in [video_stream(info, index), *audio, *subtitles] for item in ["-map", f"0:{track['index']}"]]
    seek = ["-ss", f"{max(0., key_dts - info['container_origin_s'] - .000001):.6f}"] if key_start > origin else []
    backend.command([*local_input(source), *seek, *selection, "-t", f"{key_end-key_start:.6f}", "-c", "copy",
                     "-map_chapters", "-1", "-f", CONTAINERS[target.suffix.lower()], "-y", target],
                    check=check, progress=progress)
    validation = decoded(target, check)
    expected = first_hash_at(source, index, key_start, check)
    if expected is None or expected != validation["first_video_hash"]:
        raise ValueError("Could not verify the copied first frame against the source keyframe. Try precise export")
    actual = inspect(backend, target, None, check)
    check_color(info, actual, profile, "quick")
    check_aspect(info, actual, "quick")
    validate_tracks(actual, audio, subtitles, source_codec=video_stream(info, index).get("codec_name"))
    actual_end = key_start - origin + validation["duration_s"]
    return {"mode": "quick", "encoder": "copy", "requested_s": [start, end],
            "aligned_s": [key_start-origin, key_end-origin],
            "actual_s": [key_start-origin, actual_end],
            "alignment_adjustments_s": [key_start-origin-start, actual_end-end],
            "limitations": ["Keyframe-aligned boundaries. Packet reordering and stream lead-in can affect the end.",
                            "Chapters, attachments and unselected streams are omitted. Subtitle cues are packet-aligned.",
                            "Dynamic HDR and Dolby Vision playback are unverified."], "validation": validation}


def validate_tracks(actual, audio, subtitles, source_codec=None):
    output_audio = [s for s in actual["streams"] if s["codec_type"] == "audio"]
    output_subtitles = [s for s in actual["streams"] if s["codec_type"] == "subtitle"]
    if len(output_audio) != len(audio) or len(output_subtitles) != len(subtitles):
        raise ValueError("The container did not retain all selected tracks")
    for expected, found in zip(audio, output_audio, strict=True):
        language = expected.get("tags", {}).get("language")
        found_language = found.get("tags", {}).get("language")
        if language not in (None, "und") and found_language != language:
            raise ValueError(f"The container did not retain audio language {language}")
    if source_codec and (video_stream(actual)["codec_name"] != source_codec or
            any(a.get("codec_name") != b.get("codec_name") for a, b in
                zip([*audio, *subtitles], [*output_audio, *output_subtitles], strict=True))):
        raise ValueError("Stream copy unexpectedly changed a codec")


def precise_args(source, info, start, end, audio, target, profile, *, intermediate=False):
    relative = start - info["container_origin_s"]
    seek = ["-ss", f"{relative - 5:.6f}"] if relative > 10 else []
    return ["-xerror", "-copyts", *seek, *local_input(source),
            *source_filters(profile, info, start, end, audio, montage=intermediate),
            "-map_chapters", "-1",
            "-map_metadata", "-1", "-fps_mode", "passthrough", "-enc_time_base:v", "1:1000000",
            *codec_flags(profile, info, target.suffix.lower(), audio, intermediate=intermediate),
            *(["-tag:v", "hvc1"] if profile["codec"] == "hevc" and target.suffix.lower() in (".mp4", ".mov") else []),
            "-t", f"{end-start:.6f}", "-f", "nut" if intermediate else CONTAINERS[target.suffix.lower()],
            "-y", target]


def validate_precise(backend, target, info, profile, audio, duration, check):
    validation = decoded(target, check)
    actual = inspect(backend, target, None, check)
    check_color(info, actual, profile, "precise")
    check_aspect(info, actual, "precise")
    validate_tracks(actual, audio, [])
    video = video_stream(actual)
    if (video["codec_name"] != profile["codec"] or (video["width"], video["height"]) != geometry(profile, info)
            or actual["video"]["rotation"]):
        raise ValueError("Precise export did not match the requested codec, dimensions or orientation")
    rate = number(video.get("avg_frame_rate")) or 24.
    if abs(validation["duration_s"] - duration) > max(.125, 2 / rate):
        raise ValueError("Decoded output duration does not match the selected interval")
    return validation


def run_precise(backend, source, info, start, end, audio, target, profile, check, progress):
    origin, begin, stop = coordinates(info, start, end)
    first, last, _, frames = stream_clock(source, info["video_stream"], begin, stop, check)
    if first is None:
        raise ValueError("The requested interval contains no timestamped frames")
    backend.command(precise_args(source, info, begin, stop, audio, target, profile), check=check, progress=progress)
    validation = validate_precise(backend, target, info, profile, audio, stop-begin, check)
    output_clock = validation["video"]
    if (output_clock["frames"] != frames or
            abs((output_clock["last_s"] - output_clock["first_s"]) - (last - first)) > .003):
        raise ValueError("Encoded output did not preserve the selected source frame count or presentation timeline")
    return {"mode": "precise", "encoder": ENCODERS[profile["provider"]][profile["codec"]],
            "requested_s": [start, end], "actual_source_frames_s": [first-origin, last-origin],
            "actual_s": [first-origin, first-origin+validation["duration_s"]], "validation": validation,
            "limitations": ["Re-encoded output is lossy. Rotation is applied to the encoded picture.",
                            "The profile uses 4:2:0 chroma. Subtitles, chapters and attachments are omitted."]}


def run_montage(backend, source, info, clips, audio, target, scratch, profile, check, progress):
    """Normalize each interval separately, then encode the verified sequence once."""
    w, h = geometry(profile, info)
    rate = number(video_stream(info).get("avg_frame_rate")) or 30.
    duration = sum(end - start for start, end in clips)
    space(scratch, int((w * h * 3 * rate + 2_000_000 * len(audio)) * duration) + 32 * 1048576)
    offset, signature, sequence = 0., None, []
    for i, (first, last) in enumerate(clips):
        part = scratch / f"part-{i:03}.nut"
        _, start, end = coordinates(info, first, last)
        backend.command(precise_args(source, info, start, end, audio, part, profile, intermediate=True),
                        check=check, progress=lambda value: progress(min(value + offset, offset + end - start) / 2))
        data = backend.probe(part, "-show_streams", "-show_data_hash", "sha256", check=check)
        keys = ("codec_type", "codec_name", "pix_fmt", "width", "height", "sample_rate",
                "channel_layout", "channels", "time_base", "sample_aspect_ratio", "extradata_hash")
        layout = [[stream.get(key) for key in keys] for stream in data["streams"]]
        if len(layout) != 1 + len(audio) or (signature is not None and signature != layout):
            raise ValueError("Montage segments could not be normalized to the same stream layout")
        signature = layout
        sequence += [f"file {part.name}", f"duration {end - start:.6f}"]
        offset += end - start
    listing = scratch / "segments.ffconcat"
    listing.write_text("ffconcat version 1.0\n" + "\n".join(sequence) + "\n", encoding="ascii")
    mapping = ["-map", "0:v:0", "-map", "0:a?"]
    for i, track in enumerate(audio):
        language = track.get("tags", {}).get("language")
        if language:
            mapping += [f"-metadata:s:a:{i}", "language=" + language]
    suffix = target.suffix.lower()
    backend.command(["-xerror", "-f", "concat", "-safe", "1", *local_input(listing), *mapping,
                     "-fps_mode", "passthrough", "-enc_time_base:v", "1:1000000",
                     *codec_flags(profile, info, suffix, audio), "-f", CONTAINERS[suffix], "-y", target],
                    check=check, progress=lambda value: progress((duration + value) / 2))
    validation = validate_precise(backend, target, info, profile, audio, duration, check)
    return {"mode": "precise", "encoder": ENCODERS[profile["provider"]][profile["codec"]],
            "requested_s": clips, "actual_s": [0., validation["duration_s"]], "validation": validation,
            "limitations": ["Montage clips use one source and one profile. Audio is padded across source gaps.",
                            "Video is normalized to a 4:2:0 intermediate and the montage is re-encoded once."]}
