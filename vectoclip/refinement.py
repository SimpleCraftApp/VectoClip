"""Build bounded editable clips around events while preserving the original proposal."""
from dataclasses import dataclass
from math import isfinite

from .media import SECOND
from .scoring import overlap


@dataclass(frozen=True)
class Boundaries:
    before: float = 1.
    after: float = 1.5
    minimum: float = 2.
    maximum: float = 12.
    scene: bool = True
    onset: bool = True
    continuation: bool = True
    consolidate: bool = False

    def validate(self):
        if not (all(isfinite(x) for x in (self.before, self.after, self.minimum, self.maximum)) and
                0 <= self.before <= 30 and 0 <= self.after <= 30 and .25 <= self.minimum <= self.maximum <= 120):
            raise ValueError("Invalid clip context or duration range")


def near_cut(connection, job, time, maximum_distance):
    target = round(time * SECOND)
    radius = round(maximum_distance * SECOND)
    row = connection.execute("""SELECT start FROM scenes WHERE job=? AND start BETWEEN ? AND ?
                             ORDER BY ABS(start-?),start LIMIT 1""",
                             (job, target - radius, target + radius, target)).fetchone()
    return row[0] / SECOND if row else None


def refine(connection, job, candidate, settings, audio=False):
    duration = job["duration"] / SECOND
    anchor = candidate["timestamp_s"]
    begin, end = candidate["start_s"], candidate["end_s"]
    evidence_start = max(begin, min(anchor, candidate.get("evidence_start_s", begin)))
    evidence_end = min(end, max(anchor, candidate.get("evidence_end_s", end)))
    cues = candidate.get("multimodal", {})
    sound = cues.get("acoustic") if audio else None
    if settings.onset:
        radius = round(.75 * SECOND)
        time = round(anchor * SECOND)
        spike = connection.execute("""SELECT time FROM frames WHERE job=? AND time BETWEEN ? AND ?
                                     AND motion>=.06 ORDER BY motion DESC,time LIMIT 1""",
                                   (job["id"], time - radius, time + radius)).fetchone()
        onset = sound["time_s"] if sound and sound["transient"] >= .55 else spike[0] / SECOND if spike else None
        if onset is not None and begin - .75 <= onset <= end + .75:
            evidence_start, evidence_end = min(evidence_start, onset), max(evidence_end, onset)
    evidence_start, evidence_end = max(0., evidence_start), min(duration, evidence_end)
    minimum, maximum = min(duration, settings.minimum), min(duration, settings.maximum)
    if evidence_end - evidence_start > maximum:
        # The contiguous event cannot fit. Preserve it in the report and omit this constrained proposal.
        return None
    left = max(0., evidence_start - settings.before)
    right = min(duration, evidence_end + settings.after)
    if right - left > maximum:
        slack = maximum - (evidence_end - evidence_start)
        left = max(left, evidence_start - slack / 2)
        right = min(right, left + maximum)
        left = max(0., right - maximum)
    if right - left < minimum:
        left = max(0., min(left - (minimum - (right - left)) / 2, duration - minimum))
        right = max(right, left + minimum)
    if settings.scene:
        cut = near_cut(connection, job["id"], left, .35)
        if cut is not None and cut <= evidence_start and minimum <= right - cut <= maximum:
            left = cut
        cut = near_cut(connection, job["id"], right, .35)
        if cut is not None and cut >= evidence_end and minimum <= cut - left <= maximum:
            right = cut
    if settings.continuation:
        cut = near_cut(connection, job["id"], right, .55)
        extended = min(duration, cut + .85) if cut is not None else right
        if right < extended <= left + maximum and candidate["category"] in ("action", "emotional", "cinematic"):
            right = extended
    return dict(candidate, start_s=left, end_s=right, original_start_s=begin, original_end_s=end,
                event_start_s=evidence_start, event_end_s=evidence_end)


def consolidate(candidates, maximum):
    merged = []
    for candidate in candidates:
        for index, earlier in enumerate(merged):
            begin, end = min(candidate["start_s"], earlier["start_s"]), max(candidate["end_s"], earlier["end_s"])
            if candidate["category"] == earlier["category"] and overlap(candidate, earlier) >= .50 and end - begin <= maximum:
                merged[index] = dict(earlier, start_s=begin, end_s=end,
                                     event_start_s=min(candidate["event_start_s"], earlier["event_start_s"]),
                                     event_end_s=max(candidate["event_end_s"], earlier["event_end_s"]),
                                     component_ids=[*earlier.get("component_ids", [earlier["id"]]), candidate["id"]])
                break
        else:
            merged.append(candidate)
    return merged
