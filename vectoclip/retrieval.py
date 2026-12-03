"""Context-aware candidate retrieval over the existing SQLite embedding cache."""
from collections import deque
from contextlib import closing
from dataclasses import asdict, dataclass
import json

from .media import SECOND
from .scoring import feature_rows, overlap, sound_evidence, text_vectors
from .storage import json_string, key

QUIET = frozenset(("emotional", "cinematic"))
DURATION_SCALE = {"aura": .85, "action": 1., "emotional": 1.15, "cinematic": 1.1, "custom": 1.}
LOCAL = 2 * SECOND
CONTEXT = 6 * SECOND
MAX_NEIGHBORS = 128


@dataclass(frozen=True)
class Policy:
    budget_fraction: float = 1.
    quiet_share: float = .20


def contrast(similarities, category):
    positive = sorted(category.positive, key=similarities.__getitem__, reverse=True)
    negative = sorted(category.negative, key=similarities.__getitem__, reverse=True)
    pos, neg = similarities[positive[0]], similarities[negative[0]]
    positive_pool = .78 * pos + .22 * similarities[positive[min(1, len(positive) - 1)]]
    negative_pool = .85 * neg + .15 * similarities[negative[min(1, len(negative) - 1)]]
    return positive_pool - negative_pool, positive[0], negative[0], positive_pool, negative_pool


def contexts(source):
    """Bound both sides of a timestamp neighborhood independently of duration."""
    past, future = deque(maxlen=MAX_NEIGHBORS), deque()
    current, waiting = next(source, None), next(source, None)
    while current is not None:
        time = current[0]["time"]
        while past and time - past[0][0]["time"] > CONTEXT:
            past.popleft()
        while waiting is not None and waiting[0]["time"] - time <= CONTEXT and len(future) < MAX_NEIGHBORS:
            future.append(waiting)
            waiting = next(source, None)
        yield current, past, future
        past.append(current)
        if future:
            current = future.popleft()
        else:
            current, waiting = waiting, next(source, None)


def category_score(current, neighbors, category, index, sound, mode):
    row, vector, similarity, statistics = current
    visual, pos, neg, pos_pool, neg_pool = statistics[index]
    local, shot, adjacent = neighbors
    near = [neighbor[3][index][0] for neighbor in local]
    broad = [neighbor[3][index][0] for neighbor in shot]
    context = [neighbor[3][index][0] for neighbor in adjacent]
    near_mean = sum(near) / len(near) if near else visual
    sustained = sum(broad) / len(broad) if broad else visual
    other_mean = sum(context) / len(context) if context else None
    novelty = None
    if local:
        novelty = max(0., 1. - sum(float(vector @ neighbor[1]) for neighbor in local) / len(local))
    temporal = motion = audio = 0.
    if mode in ("temporal", "full"):
        temporal = category.temporal * (.54 * (near_mean - visual) + .26 * (sustained - visual))
        if other_mean is not None and category.name in ("aura", "cinematic"):
            temporal += category.temporal * .20 * min(.08, max(0., visual - other_mean))
        if novelty is not None and category.name in ("aura", "action"):
            temporal += .08 * max(0., visual) * min(1., novelty)
        motion = .5 * category.motion * max(0., visual) * min(1., row["motion"] / .12)
    if mode in ("audio", "full") and sound is not None:
        activity = min(1., 4 * sound["onset"] + 1.5 * sound["rms"] + .25 * sound["flux"])
        audio = category.audio * max(0., visual) * activity * (1 - sound["silence"] / 2)
    return visual + temporal + motion + audio, {
        "positive_prompt": pos, "negative_prompt": neg,
        "positive_cosine": similarity[pos], "negative_cosine": similarity[neg],
        "positive_ensemble": pos_pool, "negative_ensemble": neg_pool, "visual_margin": visual,
        "near_margin": near_mean, "sustained_margin": sustained, "adjacent_shot_margin": other_mean,
        "semantic_novelty": novelty, "near_samples": len(near), "same_shot_samples": len(broad),
        "adjacent_shot_samples": len(context), "residual_motion": row["motion"],
        "camera_translation_cue": row["camera"], "audio": sound,
        "contributions": {"temporal": temporal, "motion": motion, "audio": audio},
    }


def duplicate(candidate, previous):
    distance = abs(candidate["timestamp_s"] - previous["timestamp_s"])
    shared = overlap(candidate, previous)
    if distance <= .8 or (shared >= .6 and distance < 2.):
        return True
    if candidate["category"] != previous["category"]:
        return False
    same_shot = candidate["scene_start_s"] == previous["scene_start_s"]
    if shared >= .4 and distance <= 2.:
        return True
    # Coalesce repeated near-identical prompt responses in long static shots.
    return (same_shot and distance < 10. and
            candidate["evidence"]["positive_prompt"] == previous["evidence"]["positive_prompt"] and
            abs(candidate["evidence"]["visual_margin"] - previous["evidence"]["visual_margin"]) < .025)


def union_duration(intervals):
    end = -1.
    total = 0.
    for begin, finish in sorted(intervals):
        total += max(0., finish - max(begin, end))
        end = max(end, finish)
    return total


def choose(connection, selected, policy, duration, limit, check):
    budgets = {category.name: duration * policy.budget_fraction * category.budget_share for category in selected}
    overall = duration * policy.budget_fraction
    accepted = []
    intervals = []
    per_category = {name: [] for name in budgets}
    # Reserve up to a share for quiet categories in automatic search, returning
    # unused time to the common pool.
    phases = (True, False) if policy.quiet_share and len(selected) > 1 else (False,)
    for reserve in phases:
        ceiling = overall * (policy.quiet_share if reserve else 1.)
        count_ceiling = max(1, int(limit * policy.quiet_share)) if reserve else limit
        for row in connection.execute(
                "SELECT payload FROM retrieval_scores ORDER BY score DESC,time,category"):
            check()
            if len(accepted) >= count_ceiling:
                break
            candidate = json.loads(row["payload"])
            category = candidate["category"]
            if reserve and category not in QUIET:
                continue
            if any(duplicate(candidate, old) for old in accepted):
                continue
            interval = candidate["start_s"], candidate["end_s"]
            if (union_duration([*intervals, interval]) > ceiling + 1e-9 or
                    union_duration([*per_category[category], interval]) > budgets[category] + 1e-9):
                continue
            accepted.append(candidate)
            intervals.append(interval)
            per_category[category].append(interval)
    return sorted(accepted, key=lambda candidate: (-candidate["relevance"], candidate["timestamp_s"],
                                                    candidate["category"]))


def rank_context(connection, job, provider, selected, mode, limit, before, after, check, policy):
    job_id = job["id"]
    prompts = list(dict.fromkeys(p for category in selected for p in (*category.positive, *category.negative)))
    texts = text_vectors(connection, provider, prompts, check)
    options = {"mode": mode, "limit": limit, "before_s": before, "after_s": after,
               "categories": [asdict(category) for category in selected],
               "algorithm": 2, "policy": asdict(policy)}
    search_id = key(options)
    connection.execute("""CREATE TEMP TABLE IF NOT EXISTS retrieval_scores
                       (score REAL, time INTEGER, category TEXT, payload TEXT)""")
    connection.execute("DELETE FROM retrieval_scores")
    with connection, closing(feature_rows(connection, job_id, provider.signature["dimension"],
                                           prompts, texts)) as rows:
        decorated = ((*row, tuple(contrast(row[2], category) for category in selected)) for row in rows)
        for current, past, future in contexts(decorated):
            check()
            row = current[0]
            time = row["time"]
            shot = [neighbor for neighbor in (*past, *future) if neighbor[0]["scene"] == row["scene"]]
            local = [neighbor for neighbor in shot if abs(neighbor[0]["time"] - time) <= LOCAL]
            adjacent = ([neighbor for neighbor in past if neighbor[0]["scene"] != row["scene"]][-3:] +
                        [neighbor for neighbor in future if neighbor[0]["scene"] != row["scene"]][:3])
            for index, category in enumerate(selected):
                scale = DURATION_SCALE[category.name]
                begin = max(row["scene"], time - round(before * scale * SECOND))
                end = min(row["scene_end"], time + round(after * scale * SECOND))
                if end <= begin:
                    continue
                sound = (sound_evidence(connection, job_id, time, begin, end)
                         if mode in ("audio", "full") and job["audio_done"] else None)
                score, evidence = category_score(current, (local, shot, adjacent), category, index, sound, mode)
                if score < category.threshold:
                    continue
                payload = {
                    "id": key([job_id, search_id, time, category.name])[:24],
                    "start_s": begin / SECOND, "end_s": end / SECOND, "timestamp_s": time / SECOND,
                    "source_pts": row["pts"], "source_time_base": row["time_base"],
                    "category": category.name, "relevance": score, "evidence": evidence,
                    "scene_start_s": row["scene"] / SECOND,
                    "evidence_start_s": max(row["scene"], time - LOCAL) / SECOND,
                    "evidence_end_s": min(row["scene_end"], time + LOCAL) / SECOND,
                    "context_start_s": max(0, time - CONTEXT) / SECOND,
                    "context_end_s": min(job["duration"], time + CONTEXT) / SECOND,
                    "provenance": {"job_id": job_id, "search_id": search_id, "algorithm": 2},
                }
                connection.execute("INSERT INTO retrieval_scores VALUES (?, ?, ?, ?)",
                                   (score, time, category.name, json_string(payload)))
    return options, choose(connection, selected, policy, job["duration"] / SECOND, limit, check)
