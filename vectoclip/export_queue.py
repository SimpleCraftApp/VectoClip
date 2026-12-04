"""Durable export queue with resumable clip units and no-replace publication."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import sqlite3
from time import monotonic
from uuid import uuid4

import av

from .engine import assert_unchanged, identify
from .export_media import (geometry, interval, run_montage, run_precise, run_quick, select_tracks,
                           space)
from .media_backend import Backend, CONTAINERS, ENCODERS, inspect, number, video_stream
from .storage import json_string, writer_lock


SCHEMA = """
CREATE TABLE IF NOT EXISTS exports (
    id TEXT PRIMARY KEY, source TEXT NOT NULL, digest TEXT NOT NULL, request TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'queued', cancel INTEGER NOT NULL DEFAULT 0, error TEXT
);
CREATE TABLE IF NOT EXISTS export_items (
    job TEXT REFERENCES exports(id), position INTEGER NOT NULL, output TEXT NOT NULL, clips TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'queued', done_s REAL NOT NULL DEFAULT 0, result TEXT, digest TEXT,
    PRIMARY KEY (job, position)
);
"""
DEFAULT_PROFILE = {"mode": "precise", "provider": "cpu", "codec": "h264", "color": "preserve",
                   "quality": 20, "max_edge": None, "audio_kbps": 192, "bitrate_kbps": None,
                   "audio": "default", "subtitles": "none", "fallback_precise": False, "fallback_cpu": False}


@contextmanager
def queue_db(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=5)
    try:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA synchronous=FULL")
        db.execute("PRAGMA foreign_keys=ON")
        db.executescript(SCHEMA)
        yield db
    finally:
        db.close()


def row(db, job):
    record = db.execute("SELECT * FROM exports WHERE id=?", (job,)).fetchone()
    if record is None:
        raise ValueError("Unknown export job ID")
    return record


def status(db, job=None):
    if job is None:
        return [dict(record) for record in db.execute("SELECT id,source,state,error FROM exports ORDER BY rowid")]
    result = dict(row(db, job))
    result["request"] = json.loads(result["request"])
    result["items"] = [dict(item, clips=json.loads(item["clips"]), result=json.loads(item["result"] or "null"))
                       for item in db.execute("SELECT * FROM export_items WHERE job=? ORDER BY position", (job,))]
    return result


def validate_profile(profile, path, info, montage):
    if profile["mode"] not in ("quick", "precise") or profile["color"] not in ("preserve", "sdr"):
        raise ValueError("Choose quick or precise export and preserve or SDR color")
    if (not isinstance(profile["provider"], str) or profile["provider"] not in ENCODERS or
            not isinstance(profile["codec"], str) or profile["codec"] not in ENCODERS[profile["provider"]]):
        raise ValueError("Choose a supported encoder provider and codec")
    for key, low, high in (("quality", 1, 51), ("audio_kbps", 32, 512), ("max_edge", 128, 8192),
                           ("bitrate_kbps", 200, 200000)):
        value = profile[key]
        if value is None and key in ("max_edge", "bitrate_kbps"):
            continue
        if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
            raise ValueError(f"Choose {key} from {low} through {high}")
    if any(not isinstance(profile[flag], bool) for flag in ("fallback_precise", "fallback_cpu")):
        raise ValueError("Fallback policies must be true or false")
    suffix = path.suffix.lower()
    if suffix not in CONTAINERS:
        raise ValueError("Use an MP4, MOV, MKV, WebM, AVI or TS destination")
    if profile["mode"] == "quick" and (montage or profile["color"] != "preserve" or profile["max_edge"]):
        raise ValueError("Montage, resizing and color conversion require precise export")
    if profile["mode"] == "precise" or profile["fallback_precise"] or montage:
        if (suffix == ".webm" and profile["codec"] != "av1" or suffix == ".avi" or
                suffix == ".ts" and profile["codec"] == "av1"):
            raise ValueError("This precise codec/container pair is unsupported. Use MP4 or MKV, or AV1 for WebM")
        if select_tracks(info, "subtitle", profile["subtitles"]):
            raise ValueError("Selected subtitle tracks require quick export without a precise fallback")
        tag = video_stream(info).get("codec_tag_string")
        if (any("dovi" in key.lower() or "dolby vision" in key.lower() or "hdr10+" in key.lower()
                for key in info["video"]["side_data"]) or tag in ("dvhe", "dvh1")):
            raise ValueError("Precise export of detected Dolby Vision or dynamic HDR metadata is unsupported")
        if info["video"]["rotation"] % 90:
            raise ValueError("Precise export supports right-angle display rotation")


def enqueue(db, backend, source, requested, check, protected=()):
    allowed = {"schema_version", "items", "profile", "video_stream", "source_sha256"}
    if not isinstance(requested, dict) or requested.keys() - allowed or requested.get("schema_version", 1) != 1:
        raise ValueError("Unknown export request version or fields")
    source = source.resolve(strict=True)
    source_digest, initial = identify(source, check)
    if requested.get("source_sha256") not in (None, source_digest):
        raise ValueError("Source contents differ from the candidate report")
    info = inspect(backend, source, requested.get("video_stream"), check)
    if info["decode"]["state"] != "first_frame_verified":
        raise ValueError(info["decode"]["error"])
    given = requested.get("profile", {})
    if not isinstance(given, dict) or given.keys() - DEFAULT_PROFILE.keys():
        raise ValueError("Unknown export profile fields")
    profile = dict(DEFAULT_PROFILE, **given)
    select_tracks(info, "audio", profile["audio"])
    select_tracks(info, "subtitle", profile["subtitles"])
    items = requested.get("items")
    if not isinstance(items, list) or not 1 <= len(items) <= 120:
        raise ValueError("Queue between one and 120 output files per job")
    job = uuid4().hex
    outputs, records = set(protected) | {source}, []
    for position, item in enumerate(items):
        if not isinstance(item, dict) or item.keys() != {"output", "clips"}:
            raise ValueError("Each output requires a path and ordered clips")
        path = Path(item["output"]).resolve()
        if path in outputs or path.exists():
            raise FileExistsError(f"Output path is reserved or already exists: {path}")
        clips = item["clips"]
        if not isinstance(clips, list) or not 1 <= len(clips) <= 32:
            raise ValueError("Each output takes between one and 32 intervals")
        if not all(isinstance(clip, (list, tuple)) and len(clip) == 2 and
                   all(type(value) in (float, int) for value in clip) for clip in clips):
            raise ValueError("Provide [start, end] seconds for each clip")
        ordered = [interval(*clip, info["duration_s"]) for clip in clips]
        validate_profile(profile, path, info, len(ordered) > 1)
        outputs.add(path)
        records.append((job, position, str(path), json_string(ordered)))
    assert_unchanged(source, initial)
    with db:
        db.execute("INSERT INTO exports (id,source,digest,request) VALUES (?,?,?,?)",
                   (job, str(source), source_digest, json_string({"video_stream": info["video_stream"],
                                                                  "profile": profile})))
        db.executemany("INSERT INTO export_items (job,position,output,clips) VALUES (?,?,?,?)", records)
    return job


def stage_path(item):
    path = Path(item["output"])
    return path.with_name(f".vectoclip-{item['job']}-{item['position']}{path.suffix.lower()}")


def scratch_path(backend, item):
    return backend.temporary / f"vectoclip-export-{item['job']}-{item['position']}"


def clear_scratch(folder):
    if not folder.is_dir() or folder.is_symlink() or folder.is_junction():
        return 0
    total = 0
    for part in folder.iterdir():
        if ((part.name == "segments.ffconcat" or re.fullmatch(r"part-\d{3}\.nut", part.name))
                and part.is_file() and not part.is_symlink()):
            total += part.stat().st_size
            part.unlink()
    if not any(folder.iterdir()):
        folder.rmdir()
    return total


def cleanup(db, backend):
    reclaimed = 0
    for item in db.execute("SELECT * FROM export_items WHERE state != 'ready'"):
        temporary = stage_path(item)
        if temporary.is_file() and not temporary.is_symlink():
            reclaimed += temporary.stat().st_size
            temporary.unlink()
        reclaimed += clear_scratch(scratch_path(backend, item))
    return reclaimed


def cancel(db, job):
    with db:
        record = row(db, job)
        if record["state"] not in ("complete", "failed", "canceled"):
            db.execute("""UPDATE exports SET cancel=1,
                       state=CASE WHEN state='queued' THEN 'canceled' ELSE state END WHERE id=?""", (job,))


def no_replace(temporary, output):
    if os.name == "nt":
        temporary.rename(output)
    else:
        os.link(temporary, output)
        temporary.unlink()


def publish(db, item, check):
    output, temporary = Path(item["output"]), stage_path(item)
    if output.exists():
        if identify(output, check)[0] != item["digest"]:
            raise FileExistsError(f"Output already exists: {output}")
    else:
        if identify(temporary, check)[0] != item["digest"]:
            raise ValueError("Staged output changed after validation")
        no_replace(temporary, output)
    with db:
        db.execute("UPDATE export_items SET state='complete' WHERE job=? AND position=?",
                   (item["job"], item["position"]))
    temporary.unlink(missing_ok=True)


def render(backend, item, source, info, profile, check, progress):
    temporary = stage_path(item)
    folder = scratch_path(backend, item)
    clips = json.loads(item["clips"])
    suffix = temporary.suffix.lower()
    estimate = (number(info["container"].get("bit_rate")) or 12_000_000) if profile["mode"] == "quick" else (
        (profile["bitrate_kbps"] or max(1000, geometry(profile, info)[0] * geometry(profile, info)[1] / 55)) * 1000)
    audio = select_tracks(info, "audio", profile["audio"])
    subtitles = select_tracks(info, "subtitle", profile["subtitles"])
    seconds = sum(end - start for start, end in clips)
    space(temporary.parent, int((estimate + len(audio) * profile["audio_kbps"] * 1000) / 8 * seconds * 1.5)
          + 16 * 1048576)
    if temporary.is_symlink():
        raise ValueError("Staging file cannot be a symbolic link")
    temporary.unlink(missing_ok=True)
    with temporary.open("xb"):
        pass
    fallback = []
    if profile["mode"] == "quick":
        try:
            result = run_quick(backend, source, info, *clips[0], audio, subtitles, temporary, profile, check, progress)
            return dict(result, fallback=[], container=CONTAINERS[suffix], audio_tracks=[s["index"] for s in audio],
                        subtitle_tracks=[s["index"] for s in subtitles])
        except (RuntimeError, ValueError, av.FFmpegError) as error:
            if not profile["fallback_precise"]:
                raise ValueError(f"Quick export could not be completed: {error}") from error
            fallback.append({"from": "quick", "to": "precise", "reason": str(error)})
    for attempt in range(2):
        try:
            if len(clips) > 1:
                if folder.is_symlink() or folder.is_junction():
                    raise ValueError("Montage scratch folder must be local and owned by the job")
                clear_scratch(folder)
                result = run_montage(backend, source, info, clips, audio, temporary, folder, profile, check, progress)
            else:
                result = run_precise(backend, source, info, *clips[0], audio, temporary, profile, check, progress)
            return dict(result, fallback=fallback, container=CONTAINERS[suffix],
                        audio_tracks=[s["index"] for s in audio], subtitle_tracks=[])
        except (RuntimeError, ValueError, av.FFmpegError) as error:
            if attempt or not profile["fallback_cpu"] or profile["provider"] == "cpu":
                raise
            fallback.append({"from": profile["provider"], "to": "cpu", "reason": str(error)})
            profile = dict(profile, provider="cpu")
        finally:
            clear_scratch(folder)


def run(db, backend, job, control, resume=False):
    record = row(db, job)
    if record["state"] == "complete":
        return status(db, job)
    if record["state"] != "queued" and not resume:
        raise ValueError("Use --resume for interrupted, canceled or failed jobs")
    request = json.loads(record["request"])
    source = Path(record["source"])
    with db:
        db.execute("UPDATE exports SET state='running',cancel=0,error=NULL WHERE id=?", (job,))
    last_poll = 0.

    def check():
        nonlocal last_poll
        control.check()
        if monotonic() - last_poll >= .20:
            last_poll = monotonic()
            if row(db, job)["cancel"]:
                raise KeyboardInterrupt

    active = None
    try:
        digest, source_stamp = identify(source, check)
        if digest != record["digest"]:
            raise ValueError("Source contents changed. Queue a new job for this source")
        info = inspect(backend, source, request["video_stream"], check)
        for item in db.execute("SELECT * FROM export_items WHERE job=? ORDER BY position", (job,)).fetchall():
            check()
            section = item["position"]
            if item["state"] == "complete":
                if identify(Path(item["output"]), check)[0] != item["digest"]:
                    raise ValueError("A completed output changed. Restore it or queue a new job")
                continue
            active = item
            if item["state"] == "ready":
                publish(db, item, check)
                continue
            if Path(item["output"]).exists():
                raise FileExistsError(f"Output already exists: {item['output']}")
            with db:
                db.execute("UPDATE export_items SET state='running',done_s=0 WHERE job=? AND position=?", (job, section))
            last_update = 0.
            total = sum(end - start for start, end in json.loads(item["clips"]))

            def progress(seconds):
                nonlocal last_update
                if monotonic() - last_update >= .25:
                    last_update = monotonic()
                    seconds = min(seconds, total)
                    with db:
                        db.execute("UPDATE export_items SET done_s=? WHERE job=? AND position=?", (seconds, job, section))
                    control.report("export", round(seconds * 1000000), round(total * 1000000), job_id=job, item=section)

            result = render(backend, item, source, info, request["profile"], check, progress)
            assert_unchanged(source, source_stamp)
            temporary = stage_path(item)
            with temporary.open("r+b") as stream:
                os.fsync(stream.fileno())
            hashed, _ = identify(temporary, check)
            with db:
                db.execute("""UPDATE export_items SET state='ready',result=?,digest=?,done_s=?
                           WHERE job=? AND position=?""",
                           (json_string(result), hashed, result["validation"]["duration_s"], job, section))
            ready = db.execute("SELECT * FROM export_items WHERE job=? AND position=?", (job, section)).fetchone()
            publish(db, ready, check)
        with db:
            db.execute("UPDATE exports SET state='complete' WHERE id=?", (job,))
    except (Exception, KeyboardInterrupt) as error:
        state = "canceled" if isinstance(error, KeyboardInterrupt) else "failed"
        with db:
            db.execute("UPDATE exports SET state=?,error=? WHERE id=?", (state, str(error) or None, job))
            if active is not None:
                changed = db.execute("""UPDATE export_items SET state=? WHERE job=? AND position=?
                                     AND state='running'""", (state, job, active["position"])).rowcount
                if changed and not stage_path(active).is_symlink():
                    stage_path(active).unlink(missing_ok=True)
        raise
    return status(db, job)
