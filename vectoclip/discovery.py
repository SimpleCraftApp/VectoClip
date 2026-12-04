"""Independent discovery lanes and optional audio-assisted ranking on a visual job."""
from dataclasses import dataclass
import json
from math import ceil, isfinite

from .acoustic import nearby, stream, unit
from .advisory import diverse_select, positive
from .candidates import comparable_job
from .media import SECOND
from .refinement import Boundaries, consolidate, refine
from .retrieval import union_duration
from .scoring import overlap
from .storage import key

SENSITIVITY = {"low": .53, "medium": .38, "high": .25}
MODES = ("visual", "clip-temporal", "temporal", "audio-score", "multimodal", "uniform", "scene")


@dataclass(frozen=True)
class Discovery:
    mode: str = "temporal"
    audio_weight: float = .5
    sensitivity: str = "medium"
    category: str = "auto"

    def validate(self):
        if self.mode not in MODES or self.sensitivity not in SENSITIVITY or not 0 <= self.audio_weight <= 1:
            raise ValueError("Invalid ranking method, sensitivity or audio contribution")


def sorted_rank(candidates):
    return sorted(candidates, key=lambda c: (-c["relevance"], c["timestamp_s"], c["id"]))


def nearest_frame(connection, job, time_s):
    stamp = round(time_s * SECOND)
    return connection.execute("""SELECT time,pts,time_base,scene,motion,delta,camera FROM frames
        WHERE job=? AND time BETWEEN ? AND ? ORDER BY ABS(time-?),time LIMIT 1""",
                              (job["id"], stamp - 2 * SECOND, stamp + 2 * SECOND, stamp)).fetchone()


def synthetic(job, frame, anchor, start, end, origin, strength, sound=None):
    duration = job["duration"] / SECOND
    kind = {"motion": "action", "transition": "cinematic", "quiet": "emotional", "audio": "action" if
            frame["motion"] >= .035 else "cinematic"}.get(origin, "unknown")
    return {"id": key([job["id"], "stage2c", origin, round(anchor * SECOND)])[:24], "category": kind,
            "timestamp_s": anchor, "source_pts": frame["pts"], "source_time_base": frame["time_base"],
            "source_sample_s": frame["time"] / SECOND, "start_s": max(0., start), "end_s": min(duration, end),
            "evidence_start_s": max(start, anchor - .60, 0.), "evidence_end_s": min(end, anchor + .80, duration),
            "scene_start_s": frame["scene"] / SECOND, "relevance": .24 + .28 * strength,
            "provenance": {"job_id": job["id"], "origin": origin},
            "multimodal": {"strength": strength, "motion": frame["motion"], "frame_delta": frame["delta"],
                           "acoustic": sound}}


def independent_proposals(connection, job, *, use_audio, sensitivity, check):
    duration = job["duration"] / SECOND
    persistence = min(48, max(1, ceil(duration / 12)))
    candidates = {}
    threshold = SENSITIVITY[sensitivity]

    def keep(frame, time, origin, strength, before, after, sound=None):
        if strength < threshold:
            return
        bucket = min(persistence - 1, int(time * persistence / duration))
        slot = (origin, bucket)
        if slot not in candidates or strength > candidates[slot]["multimodal"]["strength"]:
            candidates[slot] = synthetic(job, frame, time, time - before, time + after, origin, strength, sound)

    previous = None
    frames = connection.execute("SELECT time,pts,time_base,scene,delta,motion,camera FROM frames WHERE job=? ORDER BY time",
                                (job["id"],))
    for frame in frames:
        check()
        time = frame["time"] / SECOND
        motion = unit((frame["motion"] - .018) / .15) * (1. - .45 * unit(frame["camera"] / .15))
        keep(frame, time, "motion", motion, .85, 1.7)
        if frame["time"] == frame["scene"] and frame["time"] > 0:
            keep(frame, time, "transition", unit(frame["delta"] / .40), 1.3, 2.4)
        if previous is not None and previous["scene"] == frame["scene"] and frame["motion"] < .045:
            gesture = unit((previous["motion"] - frame["motion"]) / .085)
            keep(frame, time, "quiet", gesture, 1.8, 2.4)
        previous = frame
    if use_audio:
        for cue in stream(connection.execute("SELECT * FROM audio WHERE job=? ORDER BY bin", (job["id"],))):
            check()
            time = cue["time_s"]
            if cue["strength"] < threshold or time >= duration:
                continue
            frame = nearest_frame(connection, job, time)
            if frame is None:
                continue
            agreement = max(unit(frame["motion"] / .11), unit(frame["delta"] / .32))
            before, after = (1.6, 2.5) if cue["rise"] > cue["transient"] else (.85, 1.8)
            keep(frame, time, "audio", cue["strength"] * (.65 + .35 * agreement), before, after, cue)
    return sorted_rank(candidates.values())


def baseline(connection, job, mode, check):
    duration = job["duration"] / SECOND
    if mode == "scene":
        rows = connection.execute("""SELECT start,finish FROM (SELECT start,LEAD(start,1,?) OVER (ORDER BY start) AS finish
            FROM scenes WHERE job=?) WHERE finish>start ORDER BY finish-start DESC,start LIMIT 120""",
                                  (job["duration"], job["id"]))
        anchors = [(a + b) / (2 * SECOND) if b - a < 8 * SECOND else (a + 3 * SECOND) / SECOND
                   for a, b in rows]
    else:
        count = min(120, max(1, ceil(duration / 4)))
        # Midpoint order spreads early picks across the source.
        anchors = []
        pending = [(0, count)]
        for start, end in pending:
            middle = (start + end) // 2
            anchors.append((middle + .5) * duration / count)
            pending.extend((a, b) for a, b in ((start, middle), (middle + 1, end)) if a < b)
    result = []
    for index, time in enumerate(anchors):
        check()
        frame = nearest_frame(connection, job, time)
        if frame is not None:
            result.append(synthetic(job, frame, time, time - 1.5, time + 2., mode, 1. / (1. + index)))
    return result


def discover(connection, report, options, check, context=None):
    options.validate()
    if report.get("search", {}).get("policy", {}).get("budget_fraction", 1.) != 1.:
        raise ValueError("Use an unbudgeted CLIP visual or temporal report")
    if report.get("search", {}).get("mode") not in ("visual", "temporal"):
        raise ValueError("Use a visual or temporal report and collect audio separately")
    job = comparable_job(connection, report)
    if context and (context.get("job_id") != job["id"] or context.get("source_sha256") != job["source"] or
                    context.get("custom_query") is not None):
        raise ValueError("Use matching automatic contextual evidence for this visual job")
    selected_categories = report.get("search", {}).get("categories", ())
    query = [category["positive"] for category in selected_categories if category["name"] == "custom"]
    if options.category == "custom" and not query:
        raise ValueError("Create a custom CLIP report with --category custom and --prompt first")
    audio_info = json.loads(job["audio_info"]) if job["audio_done"] else {"state": "not_analyzed"}
    audio_mode = options.mode in ("audio-score", "multimodal") and options.audio_weight > 0
    if audio_mode and audio_info["state"] in ("available", "partial"):
        count = connection.execute("SELECT count(*) FROM audio WHERE job=?", (job["id"],)).fetchone()[0]
        if count != audio_info["windows"]:
            audio_info = dict(audio_info, state="cache_incomplete", observed_windows=count)
    use_audio = audio_mode and audio_info["state"] in ("available", "partial")
    if options.mode in ("uniform", "scene"):
        return baseline(connection, job, options.mode, check), job, audio_info

    visual = list(report["candidates"])
    if options.mode == "visual":
        visual = sorted_rank(dict(item, relevance=item["evidence"]["visual_margin"]) for item in visual)
    original = sorted_rank(visual)
    replies = {o["candidate_id"]: o.get("result") for o in (context or {}).get("observations", ())}
    result = []
    for index, item in enumerate(original):
        check()
        if options.category not in ("auto", item["category"]):
            continue
        if options.mode in ("visual", "clip-temporal"):
            result.append(item)
            continue
        rank = .90 - .55 * index / max(1, len(original) - 1)
        motion = item["evidence"].get("residual_motion") or 0.
        change = item["evidence"].get("semantic_novelty") or 0.
        sound = nearby(connection, job["id"], item["timestamp_s"]) if use_audio else None
        support = positive(replies.get(item["id"])) if not query else False
        agreement = .45 + .55 * max(unit(motion / .12), unit(change / .35))
        bonus = (.18 * options.audio_weight * sound["strength"] * agreement) if sound else 0.
        result.append(dict(item, relevance=rank + bonus + (.06 if support else 0.),
                           multimodal={"visual_relevance": item["relevance"], "motion": motion, "acoustic": sound,
                                       "audio_bonus": bonus, "context_bonus": support}))
    if options.mode in ("temporal", "audio-score", "multimodal") and not query and options.category != "custom":
        extras = independent_proposals(connection, job, use_audio=use_audio and options.mode == "multimodal",
                                      sensitivity=options.sensitivity, check=check)
        for candidate in extras:
            if options.category not in ("auto", candidate["category"]):
                continue
            if candidate["provenance"]["origin"] == "audio":
                candidate = dict(candidate, relevance=.24 + (candidate["relevance"] - .24) * options.audio_weight)
            existing = [item for item in result if abs(candidate["timestamp_s"] - item["timestamp_s"]) <= 1.75]
            if not any(overlap(candidate, item) >= .60 for item in existing):
                result.append(candidate)
    return sorted_rank(result), job, audio_info


def choose(ranked, limit, max_clips, selector, diversity):
    if selector == "diverse":
        return diverse_select(ranked, limit, max_clips=max_clips)
    picks, intervals, lanes = [], [], {}
    def add(candidate, category_limit):
        category = candidate["category"]
        interval = candidate["start_s"], candidate["end_s"]
        if (len(picks) >= max_clips or any(overlap(candidate, earlier) >= .4 for earlier in picks) or
                union_duration([*intervals, interval]) > limit + 1e-9 or
                union_duration([*lanes.get(category, []), interval]) > category_limit + 1e-9):
            return
        picks.append(candidate)
        intervals.append(interval)
        lanes.setdefault(category, []).append(interval)

    if diversity and len({item["category"] for item in ranked}) > 1:
        for item in ranked:
            add(item, .60 * limit)
    for item in ranked:
        add(item, limit)
    return sorted_rank(picks)


def prepare(ranked, connection, job, boundaries, *, audio, check):
    if boundaries is None:
        return ranked
    boundaries.validate()
    ready = []
    for candidate in ranked:
        check()
        proposed = refine(connection, job, candidate, boundaries, audio=audio)
        if proposed is not None:
            ready.append(proposed)
    return consolidate(ready, boundaries.maximum) if boundaries.consolidate else ready


def clip_budget(duration, seconds, percent):
    if seconds is not None and (not isfinite(seconds) or seconds <= 0):
        raise ValueError("Duration budget must be a positive number of seconds")
    if percent is not None and not 0 < percent <= 100:
        raise ValueError("Duration percentage must be greater than 0 and at most 100")
    return min(duration, seconds) if seconds is not None else duration * (percent or 100.) / 100.
