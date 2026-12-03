"""Bounded prompt-based multimodal ranking with explicit ablation modes."""
from dataclasses import asdict, dataclass
import json
from math import isfinite

import numpy as np

from .audio import WINDOW_US
from .media import SECOND
from .storage import CacheError, json_string, key, pack, unpack

DEFAULT_NEGATIVE = ("an ordinary uneventful scene", "a static title card with text")
CATEGORIES = {
    "aura": ("a powerful hero making a dramatic entrance", "a confident character in a striking heroic pose"),
    "action": ("a fast action fight with characters in combat", "an intense chase or struggle"),
    "emotional": ("a quiet emotional moment with a sad character", "a tender embrace or a person crying"),
    "cinematic": ("an epic cinematic landscape or dramatic spectacle", "a breathtaking wide shot with dramatic lighting"),
}
ENSEMBLES = {
    "aura": (
        ("a dramatic character entrance that draws everyone's attention",
         "a determined hero stepping out of shadow into a spotlight",
         "a triumphant character standing tall after winning",
         "a sudden close-up of a resolute face before a showdown",
         "a striking reveal of an imposing character"),
        ("someone entering a room casually", "a person walking to a meeting",
         "an ordinary talking head looking at the camera", "a character standing idly",
         "a menu or title card with an illustrated character"),
    ),
    "action": (
        ("a physical struggle between opponents exchanging blows",
         "a desperate dodge or counterattack during a fight",
         "a fast chase as someone narrowly escapes",
         "a decisive scoring play or competitors lunging for a ball",
         "a decisive battle or victory during a video game"),
        ("players waiting or warming up during a game", "routine movement through a video game",
         "a camera moving over a landscape", "people casually walking past each other",
         "a sports scoreboard or a person watching a match"),
    ),
    "emotional": (
        ("a character holding back tears in a vulnerable reaction",
         "a quiet moment of grief with a downcast expression",
         "a gentle touch or embrace as one character comforts another",
         "a bittersweet goodbye or tender reunion between characters",
         "a small look of relief after an emotionally difficult moment"),
        ("a neutral face in an ordinary close-up", "a relaxed interview with two people talking",
         "a character looking at a shop counter", "a posed smile or portrait",
         "a routine conversation with no visible change in expression"),
    ),
    "cinematic": (
        ("an epic reveal of a vast world or an immense structure",
         "a spectacular change in the scene as light and scale are revealed",
         "a cinematic wide shot of a decisive spectacle",
         "a striking silhouette at the climax of an unfolding scene",
         "a dramatic composition with a figure dwarfed by a vast environment"),
        ("a bright ordinary landscape with nothing happening", "a static stock travel shot",
         "a game camera slowly panning over familiar scenery", "a title card or credits",
         "an empty room in ordinary daylight"),
    ),
}
# Visual margins anchor every mode. Positive boosts are gated by a visual
# match, and category-specific ceilings keep motion and sound subordinate.
WEIGHTS = {"aura": (0.25, 0.05, 0.07), "action": (0.25, 0.18, 0.12),
           "emotional": (0.28, 0.02, 0.02), "cinematic": (0.26, 0.04, 0.08),
           "custom": (0.25, 0.06, 0.05)}


@dataclass(frozen=True)
class Category:
    name: str
    positive: tuple[str, ...]
    negative: tuple[str, ...]
    temporal: float
    motion: float
    audio: float
    threshold: float
    budget_share: float = 1.


def categories(category, positive=(), negative=(), overrides=None, threshold=None, *, enhanced=False):
    overrides = overrides if overrides is not None else {}
    if not isinstance(overrides, dict) or overrides.keys() - (CATEGORIES.keys() | {"custom"}):
        raise ValueError("Scoring options must be keyed by a known category")
    names = tuple(CATEGORIES) if category == "auto" else (category,)
    if category == "custom" and not positive:
        raise ValueError("Custom ranking requires at least one --prompt")
    if category == "auto" and positive:
        raise ValueError("Select a category or custom mode to supply positive prompts")
    output = []
    for name in names:
        time, motion, audio = WEIGHTS[name]
        defaults = ENSEMBLES.get(name) if enhanced else None
        pos, neg = defaults or (CATEGORIES.get(name), DEFAULT_NEGATIVE)
        settings = {"positive": positive or pos, "negative": negative or neg,
                    "temporal": time, "motion": motion, "audio": audio,
                    "threshold": 0.012 if enhanced else 0.025, "budget_share": 1.}
        override = overrides.get(name, {})
        if not isinstance(override, dict) or override.keys() - settings.keys():
            raise ValueError(f"Invalid scoring settings for {name}")
        settings.update(override)
        if positive:
            settings["positive"] = positive
        if negative:
            settings["negative"] = negative
        if threshold is not None:
            settings["threshold"] = threshold
        for label in ("positive", "negative"):
            values = settings[label]
            if (not isinstance(values, (tuple, list)) or not 1 <= len(values) <= 16 or
                    any(not isinstance(p, str) or not p.strip() or len(p) > 4096 for p in values)):
                raise ValueError(f"Provide 1–16 nonempty {label} prompts for {name}")
            settings[label] = tuple(dict.fromkeys(values))
        for label in ("temporal", "motion", "audio", "threshold", "budget_share"):
            value = settings[label]
            lower = -2 if label == "threshold" else 0
            upper = 2 if label == "threshold" else 1
            if not isinstance(value, (float, int)) or not isfinite(value) or not lower <= value <= upper:
                raise ValueError(f"{label} must be between {lower} and {upper}")
        output.append(Category(name=name, **settings))
    return output


def text_vectors(connection, provider, prompts, check):
    signature = key(provider.signature)
    dimension = provider.signature["dimension"]
    vectors, missing = {}, []
    for prompt in prompts:
        row = connection.execute("SELECT embedding, digest FROM texts WHERE provider=? AND prompt=?",
                                 (signature, prompt)).fetchone()
        if row is not None:
            try:
                vectors[prompt] = unpack(*row, dimension)
                continue
            except CacheError:
                pass
        missing.append(prompt)
    for offset in range(0, len(missing), 16):
        check()
        batch = missing[offset:offset + 16]
        embeddings = provider.texts(batch)
        with connection:
            for prompt, vector in zip(batch, embeddings, strict=True):
                data, digest = pack(vector, dimension)
                connection.execute("INSERT OR REPLACE INTO texts VALUES (?, ?, ?, ?)",
                                   (signature, prompt, data, digest))
                vectors[prompt] = unpack(data, digest, dimension)
    return np.stack([vectors[p] for p in prompts])


def feature_rows(connection, job_id, dimension, prompts, texts):
    cursor = connection.execute(
        """SELECT frames.*, COALESCE(
            (SELECT MIN(start) FROM scenes WHERE job=frames.job AND start>frames.scene),
            jobs.duration) AS scene_end
           FROM frames JOIN jobs ON jobs.id=frames.job WHERE frames.job=? ORDER BY frames.time""",
        (job_id,))
    try:
        for row in cursor:
            vector = unpack(row["embedding"], row["digest"], dimension)
            similarities = texts @ vector
            yield row, vector, dict(zip(prompts, map(float, similarities), strict=True))
    finally:
        cursor.close()


def margin(scores, category):
    positive = max(category.positive, key=scores.__getitem__)
    negative = max(category.negative, key=scores.__getitem__)
    return scores[positive] - scores[negative], positive, negative


def sound_evidence(connection, job_id, time, begin, end):
    rows = connection.execute(
        """SELECT rms, peak, flux, onset, silence, coverage FROM audio WHERE job=? AND bin BETWEEN ? AND ?
           AND coverage >= 0.25 ORDER BY onset DESC, bin LIMIT 1""",
        (job_id, max(begin, time - WINDOW_US) // WINDOW_US,
         (min(end - 1, time + WINDOW_US)) // WINDOW_US)).fetchone()
    return dict(rows) if rows is not None else None


def score_category(current, neighbors, sound, category, mode):
    row, vector, similarities = current
    visual, positive, negative = margin(similarities, category)
    score = visual
    mean, consistency, novelty = visual, None, None
    motion = float(row["motion"])
    temporal_add = motion_add = audio_add = 0.
    if mode in ("temporal", "full"):
        if neighbors:
            mean = sum(margin(n[2], category)[0] for n in neighbors) / len(neighbors)
            consistency = sum(float(n[1] @ vector) for n in neighbors) / len(neighbors)
            novelty = max(0., 1. - consistency)
            temporal_add = category.temporal * max(-0.12, min(0.12, mean - visual))
        motion_add = category.motion * max(0., visual) * min(1., motion / 0.12)
    if mode in ("audio", "full") and sound is not None:
        activity = min(1., sound["onset"] * 4 + sound["rms"] * 1.5 + sound["flux"] * 0.25)
        audio_add = category.audio * max(0., visual) * activity * (1 - sound["silence"] / 2)
    score += temporal_add + motion_add + audio_add
    return score, {
        "positive_prompt": positive, "negative_prompt": negative,
        "positive_cosine": similarities[positive], "negative_cosine": similarities[negative],
        "visual_margin": visual, "neighbor_visual_margin": mean,
        "neighbor_consistency": consistency, "semantic_novelty": novelty,
        "frame_delta": row["delta"], "residual_motion": motion, "camera_translation_cue": row["camera"],
        "scene_duration_s": (row["scene_end"] - row["scene"]) / SECOND,
        "audio": sound, "contributions": {"temporal": temporal_add, "motion": motion_add, "audio": audio_add},
    }


def overlap(left, right):
    shared = max(0., min(left["end_s"], right["end_s"]) - max(left["start_s"], right["start_s"]))
    total = max(left["end_s"], right["end_s"]) - min(left["start_s"], right["start_s"])
    return shared / total if total > 0 else 0.


def rank(connection, job, provider, selected, mode, limit, before, after, check):
    job_id = job["id"]
    prompts = list(dict.fromkeys(p for category in selected for p in (*category.positive, *category.negative)))
    texts = text_vectors(connection, provider, prompts, check)
    connection.execute("CREATE TEMP TABLE IF NOT EXISTS candidate_scores (score REAL, time INTEGER, payload TEXT)")
    connection.execute("DELETE FROM candidate_scores")
    options = {"mode": mode, "limit": limit, "before_s": before, "after_s": after,
               "categories": [{k: v for k, v in asdict(category).items() if k != "budget_share"}
                              for category in selected], "algorithm": 1}
    with connection:
        source = feature_rows(connection, job_id, provider.signature["dimension"], prompts, texts)
        try:
            previous, current, following = None, next(source, None), next(source, None)
            while current is not None:
                check()
                row = current[0]
                time = row["time"]
                neighbors = [x for x in (previous, following) if x is not None
                             and x[0]["scene"] == row["scene"] and abs(x[0]["time"] - time) <= 3 * SECOND]
                begin = max(row["scene"], time - round(before * SECOND))
                end = min(row["scene_end"], time + round(after * SECOND))
                sound = (sound_evidence(connection, job_id, time, begin, end)
                         if mode in ("audio", "full") and job["audio_done"] and end > begin else None)
                for category in selected:
                    score, evidence = score_category(current, neighbors, sound, category, mode)
                    if score >= category.threshold and end > begin:
                        payload = {
                            "start_s": begin / SECOND, "end_s": end / SECOND,
                            "timestamp_s": time / SECOND, "source_pts": row["pts"],
                            "source_time_base": row["time_base"], "category": category.name,
                            "relevance": score, "evidence": evidence,
                        }
                        connection.execute("INSERT INTO candidate_scores VALUES (?, ?, ?)",
                                           (score, time, json_string(payload)))
                previous, current, following = current, following, next(source, None)
        finally:
            source.close()
    candidates = []
    for row in connection.execute("SELECT payload FROM candidate_scores ORDER BY score DESC, time, payload"):
        check()
        candidate = json.loads(row["payload"])
        if any(overlap(candidate, other) >= 0.25 for other in candidates):
            continue
        candidates.append(candidate)
        if len(candidates) >= limit:
            break
    return options, candidates
