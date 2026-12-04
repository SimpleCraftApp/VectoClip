"""Advisory contextual scoring and bounded duration selection."""
from .retrieval import union_duration
from .scoring import overlap


RANKINGS = ("boost", "bounded", "guarded")
PLACEHOLDERS = {"visible event", "visible change", "inferred meaning", "counterevidence", "event", "change"}


def positive(reply, custom=False):
    if not reply or not reply["sufficient"] or reply["relevance"] < 2:
        return False
    category = reply["category"]
    if (category != "custom" if custom else category in ("custom", "ordinary", "insufficient")):
        return False
    if any(reply[field].lower().strip(" .") in PLACEHOLDERS for field in ("event", "change")):
        return False
    citations = reply["support"]
    return len(citations) >= 2 and citations[-1]["timestamp_s"] - citations[0]["timestamp_s"] >= .25


def original_or_guarded(candidate, reply):
    start, end = candidate["start_s"], candidate["end_s"]
    clip = reply["clip"]
    proposal = dict(start_s=max(start - .75, clip["start_s"]), end_s=min(end + .75, clip["end_s"]))
    length = end - start
    if (proposal["end_s"] - proposal["start_s"] >= max(min(1.5, length), .75 * length) and
            overlap(proposal, candidate) >= .60 and
            all(proposal["start_s"] <= f["timestamp_s"] <= proposal["end_s"] for f in reply["support"])):
        return dict(candidate, **proposal, original_start_s=start, original_end_s=end)
    return candidate


def advisory_rankings(visual, reviewed, observations, *, custom=False, visual_query_matches=False):
    original = [c for c in visual if not custom or (visual_query_matches and c["category"] == "custom")]
    original = sorted(original, key=lambda c: (-c["relevance"], c["timestamp_s"], c["id"]))
    replies = {row["candidate_id"]: row.get("result") for row in observations}
    scores = {item["id"]: .95 - .55 * index / max(1, len(original) - 1)
              for index, item in enumerate(original)}
    candidates = {c["id"]: c for c in original}
    if not (custom and visual_query_matches):
        for item in reviewed:
            candidates.setdefault(item["id"], item)
    rankings = {name: [] for name in RANKINGS}
    for identity, item in candidates.items():
        reply = replies.get(identity)
        supported = positive(reply, custom)
        score = scores.get(identity)
        if score is None and not supported:
            continue
        base = score if score is not None else (.50 if custom else .27)
        gain = reply["relevance"] / 4 if supported else 0.
        category = item["category"] if score is not None else reply["category"]
        common = dict(item, category=category, visual_relevance=item["relevance"],
                      contextual_support=supported)
        boosted = dict(common, relevance=base + .16 * gain)
        bounded = dict(common, relevance=base + (.08 if score is None or category == reply["category"]
                                                  else .04) * gain) if supported else dict(common, relevance=base)
        rankings["boost"].append(boosted)
        rankings["bounded"].append(bounded)
        rankings["guarded"].append(original_or_guarded(bounded, reply) if supported else bounded)
    for items in rankings.values():
        items.sort(key=lambda c: (-c["relevance"], -c["visual_relevance"], c["timestamp_s"], c["id"]))
    return rankings


def diverse_select(ranked, limit, category=None, *, max_clips=None):
    """Compare up to 24 alternatives per step, then backfill from the remaining rank."""
    eligible = [c for c in ranked if (category is None or c["category"] == category)
                and 0 < c["end_s"] - c["start_s"] <= limit + 1e-9]
    if not eligible:
        return []

    def extend(state, index):
        picks, intervals, categories, merit, used = state
        candidate = eligible[index]
        if (max_clips is not None and len(picks) >= max_clips or
                any(overlap(candidate, eligible[i]) >= .40 for i in picks)):
            return None
        duration = candidate["end_s"] - candidate["start_s"]
        interval = candidate["start_s"], candidate["end_s"]
        total = union_duration([*intervals, interval])
        if total > limit + 1e-9 or total - used < min(.25, duration):
            return None
        quality = 1. - .65 * index / max(1, len(eligible) - 1)
        return ((*picks, index), (*intervals, interval), categories | {candidate["category"]},
                merit + quality * ((total - used) / limit) ** .7, total)

    def objective(state):
        picks, _, categories, merit, used = state
        return merit + .30 * used / limit + .07 * len(categories), used, tuple(-i for i in picks)

    states = [((), (), frozenset(), 0., 0.)]
    for index in range(min(48, len(eligible))):
        additions = [state for previous in states if (state := extend(previous, index)) is not None]
        states = sorted([*states, *additions], key=objective, reverse=True)[:24]
    best = states[0]
    for index in range(len(eligible)):
        added = extend(best, index)
        if added is not None:
            best = added
    return [eligible[index] for index in sorted(best[0])]
