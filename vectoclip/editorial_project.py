"""Stage 4 editor state, bounded source navigation and portable feedback records."""
from contextlib import closing
from fractions import Fraction
from math import ceil, isfinite
from pathlib import Path
import re
from string import Formatter

import av

from .engine import identify, source_state
from .export_media import interval
from .media import DecodeHealth, SECOND, timestamp
from .media_preview import frame_at, thumbnail
from .storage import project as database


def editor_state(values, duration=None):
    if not isinstance(values, dict) or values.get("version", 1) != 1:
        raise ValueError("The editing state has an unsupported version.")
    edits = values.get("edits", [])
    order = values.get("order", [])
    if not isinstance(edits, list) or len(edits) > 1500 or not isinstance(order, list) or len(order) > 1500:
        raise ValueError("Too many clip edits in this project.")
    identifiers = set()
    for clip in edits:
        if not isinstance(clip, dict):
            raise ValueError("Invalid clip edit.")
        tag = clip.get("id")
        if not isinstance(tag, str) or not 1 <= len(tag) <= 128 or tag in identifiers:
            raise ValueError("Each clip needs a unique identifier.")
        identifiers.add(tag)
        interval(clip["start_s"], clip["end_s"], duration)
        if len(clip.get("name", "")) > 120 or len(clip.get("notes", "")) > 4000:
            raise ValueError("Clip names or feedback notes exceed the editing limit.")
        if clip.get("decision") not in (None, "useful", "irrelevant", "missed"):
            raise ValueError("Unknown editorial decision.")
    if not all(isinstance(tag, str) and 1 <= len(tag) <= 128 for tag in order) or len(set(order)) != len(order):
        raise ValueError("Invalid montage order.")
    for mark in (values.get("inPoint"), values.get("outPoint")):
        if mark is not None and (not isfinite(mark) or mark < 0 or (duration is not None and mark > duration + .002)):
            raise ValueError("Timeline marks must be within the source.")
    return {"version": 1, "edits": edits, "order": order, "inPoint": values.get("inPoint"), "outPoint": values.get("outPoint")}


def identity(source, manifest, check):
    stamp = source_state(source)
    if list(stamp) != manifest.get("source_state"):
        digest, stamp = identify(source, check)
        if digest != manifest["source_sha256"]:
            raise ValueError("The source contents changed. Relink the original file before previewing.")
    return manifest["source_sha256"], stamp


def window(manifest, request, files, settings, check):
    times = request.get("times", [])
    if (not isinstance(times, list) or len(times) > 9 or
            not all(isinstance(t, (int, float)) and isfinite(t) and t >= 0 for t in times)):
        raise ValueError("Request at most nine visible thumbnail times.")
    probe = manifest["probe"]
    path, index = Path(manifest["source"]), probe["video_stream"]
    origin = round(probe["decode"]["origin_s"] * SECOND)
    frames = []
    if times:
        snapshot = identity(path, manifest, check)
        for point in times:
            check()
            try:
                result = thumbnail(path, index, point, 160, Path(settings["thumbnails"]),
                                   settings["thumbnail_limit_mib"] * 1048576, check,
                                   identified=snapshot, origin=origin)
            except ValueError as error:
                if str(error) != "There is no readable video frame at or after this time":
                    raise
                continue
            frames.append({key: result[key] for key in ("requested_s", "actual_s", "path")})
    result = {"frames": frames, "_assets": [frame["path"] for frame in frames]}
    db = files / "analysis.sqlite3"
    if request.get("waveform") and db.is_file() and manifest.get("analysis_id"):
        start, end = interval(request["start"], request["end"], probe.get("duration_s"))
        with database(db, writable=False) as connection:
            result["envelope"] = envelope(connection, manifest["analysis_id"], start, end)
    return result


def envelope(connection, job, start, end):
    lower = int(start * 2)
    last = max(lower + 1, ceil(end * 2))
    size = max(1, ceil((last - lower) / 192))
    rows = connection.execute("""SELECT (bin - ?) / ? AS bucket, MAX(peak) FROM audio
        WHERE job=? AND bin>=? AND bin<? GROUP BY bucket""", (lower, size, job, lower, last)).fetchall()
    peaks = [0.] * ceil((last - lower) / size) if rows else []
    for index, peak in rows:
        peaks[index] = max(0., min(1., peak))
    return {"start_s": lower / 2, "end_s": (lower + size * len(peaks)) / 2, "peaks": peaks}


def step(manifest, value, backward, check):
    if not isfinite(value) or value < 0:
        raise ValueError("Choose a valid playhead timestamp.")
    probe, path = manifest["probe"], Path(manifest["source"])
    origin = round(probe["decode"]["origin_s"] * SECOND)
    index, clock = probe["video_stream"], origin + round(value * SECOND)
    identity(path, manifest, check)
    if not backward:
        _, position = frame_at(path, index, clock + 500, check)
    else:
        position = None
        with av.open(str(path), options={"protocol_whitelist": "file"}) as container:
            stream = container.streams[index]
            stream.codec_context.thread_count = 2
            before = max(origin, clock - 5 * SECOND)
            if before > origin:
                container.seek(int(Fraction(before, SECOND) / stream.time_base), stream=stream, backward=True)
            with closing(DecodeHealth().frames(container, stream, check)) as frames:
                for frame in frames:
                    pts = timestamp(frame)
                    if pts is None:
                        continue
                    if pts >= clock - 500:
                        break
                    position = pts
        if position is None:
            raise ValueError("No previous decoded frame was found.")
    return {"position": max(0., (position - origin) / SECOND)}


def output_name(template, project_name, clip, index, unique):
    if not template:
        return f"clip-{unique}-{index:02}"
    if not isinstance(template, str) or len(template) > 120:
        raise ValueError("Output naming templates are limited to 120 characters.")
    values = {"project": project_name, "clip": clip or "highlight", "index": f"{index:02}", "id": unique}
    for _, name, spec, conversion in Formatter().parse(template):
        if name is not None and (name not in values or spec or conversion):
            raise ValueError("Use only {project}, {clip}, {index}, and {id} in the output template.")
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", template.format_map(values)).strip(" .")[:150]
    if not name or re.fullmatch(r"(?i:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?", name):
        raise ValueError("Choose an output filename Windows can use.")
    return name


def feedback(manifest, discovery, analysis):
    generated = {clip["id"]: clip for clip in discovery.get("ranked", [])}
    decisions = []
    for edit in manifest["editor"]["edits"]:
        if not edit.get("decision"):
            continue
        original = generated.get(edit.get("origin_id", edit["id"]))
        decisions.append({"id": edit["id"], "decision": edit["decision"], "name": edit.get("name"),
                          "category": edit["category"], "start_s": edit["start_s"], "end_s": edit["end_s"],
                          "notes": edit.get("notes", ""), "deleted": bool(edit.get("deleted")), "proposal": original})
    return {"review_version": 1, "source_sha256": manifest["source_sha256"],
            "media": Path(manifest["source"]).name, "video_stream": manifest["probe"]["video_stream"],
            "analysis_id": manifest.get("analysis_id"), "configuration": manifest.get("options", {}),
            "analysis": analysis.get("analysis"), "model": analysis.get("model"), "decisions": decisions}
