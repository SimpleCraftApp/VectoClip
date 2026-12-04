"""Bounded, media-only candidate planning for the contextual pass."""
from collections import defaultdict, deque
from dataclasses import dataclass
import math

from .media import SECOND
from .scoring import overlap
from .storage import key, resolve


@dataclass(frozen=True)
class ContextProfile:
    candidates: int
    frames: int
    edge: int
    radius: float
    sampling: str
    new_tokens: int


PROFILES = {
    "balanced": ContextProfile(8, 6, 224, 4., "uniform", 230),
    "deep": ContextProfile(20, 10, 320, 6., "adaptive", 280),
}


def validate_profile(profile):
    if not (1 <= profile.candidates <= 160 and 2 <= profile.frames <= 24 and
            128 <= profile.edge <= 512 and .5 <= profile.radius <= 6. and
            64 <= profile.new_tokens <= 384 and profile.sampling in ("uniform", "adaptive")):
        raise ValueError("Candidate, context, frame, or generation limits are out of range")


def comparable_job(connection, report):
    if report.get("handoff_version") != 1:
        raise ValueError("Use a Stage 2A context retrieval report")
    job = resolve(connection, report["job_id"])
    if not job["video_done"] or job["source"] != report["source_sha256"]:
        raise ValueError("Visual job is incomplete or has a different source")
    if job["duration"] != round(report["media"]["duration_s"] * SECOND):
        raise ValueError("Visual job duration differs from the report")
    return job


def context(candidate, duration, radius):
    when = candidate["timestamp_s"]
    return dict(candidate, context_start_s=round(max(0., when - radius), 6),
                context_end_s=round(min(duration, when + radius), 6))


def generated(row, job_id, duration, origin, radius):
    when = row["time"] / SECOND
    category = {"quiet": "emotional", "action": "action", "transition": "cinematic",
                "coverage": "unknown"}[origin]
    before, after = (1., 1.75) if origin == "action" else (1.75, 2.25)
    start, end = max(0., when - before), min(duration, when + after)
    return context({
        "id": key([job_id, row["time"], origin])[:24], "start_s": start, "end_s": end,
        "timestamp_s": when, "source_pts": row["pts"], "source_time_base": row["time_base"],
        "category": category, "relevance": 0., "evidence_start_s": start, "evidence_end_s": end,
        "scene_start_s": row["scene"] / SECOND,
        "evidence": {"residual_motion": row["motion"], "frame_delta": row["delta"]},
        "provenance": {"job_id": job_id, "origin": origin},
    }, duration, radius)


def near_duplicate(candidate, other):
    if candidate["id"] == other["id"]:
        return True
    delta = abs(candidate["timestamp_s"] - other["timestamp_s"])
    if delta > 2.:
        return False
    left, right = ({"start_s": item["context_start_s"], "end_s": item["context_end_s"]}
                   for item in (candidate, other))
    return delta < .7 or overlap(left, right) >= .80


def timeline_proposals(connection, job, profile):
    """Choose bounded representatives across equal time buckets."""
    buckets = max(1, math.ceil(profile.candidates / 3))
    span = job["duration"]
    groups = defaultdict(deque)
    for i in range(buckets):
        low, high = span * i // buckets, span * (i + 1) // buckets
        for origin, where, ordering in (
        ("coverage", "1=1", "ABS(time-?)"),
        ("quiet", "motion<=.045", "ABS(time-?)"),
        ("action", "motion>=.025", "motion DESC, ABS(time-?)"),
        ("transition", "time=scene AND time>0", "delta DESC, ABS(time-?)")):
            # SQL fragments are fixed above; caller-controlled values are parameters.
            row = connection.execute(f"""SELECT time,pts,time_base,scene,motion,delta FROM frames
                WHERE job=? AND time>=? AND time<? AND {where}
                ORDER BY {ordering},time LIMIT 1""",
                                     (job["id"], low, high, (low + high) // 2)).fetchone()
            if row is not None:
                groups[origin].append(generated(row, job["id"], span / SECOND, origin, profile.radius))
    return groups


def plan(connection, report, profile, *, broad=True):
    validate_profile(profile)
    if report.get("search", {}).get("policy", {}).get("budget_fraction", 1.) != 1.:
        raise ValueError("Create the visual report at 100% duration before planning contextual inference")
    job = comparable_job(connection, report)
    duration = job["duration"] / SECOND
    semantic = deque(context(dict(c, provenance=dict(c["provenance"], origin="clip")), duration,
                             profile.radius) for c in report["candidates"])
    selected = []

    def take(queue):
        while queue:
            item = queue.popleft()
            if not any(near_duplicate(item, old) for old in selected):
                selected.append(item)
                return True
        return False

    if not broad:
        while len(selected) < profile.candidates and take(semantic):
            pass
    else:
        categories = defaultdict(deque)
        for item in semantic:
            categories[item["category"]].append(item)
        timeline = timeline_proposals(connection, job, profile)
        lanes = [semantic, categories["emotional"], timeline["coverage"], categories["action"],
                 timeline["transition"], categories["aura"], timeline["quiet"],
                 categories["cinematic"], timeline["action"], categories["custom"]]
        while len(selected) < profile.candidates:
            progressed = False
            for queue in lanes:
                progressed |= take(queue)
                if len(selected) == profile.candidates:
                    break
            if not progressed:
                break
    return {**report, "plan_version": 1, "pool_kind": "broad" if broad else "fixed",
            "candidate_limit": profile.candidates, "context_radius_s": profile.radius, "candidates": selected}
