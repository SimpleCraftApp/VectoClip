"""Bounded, source-relative acoustic cues from the existing half-second bins."""
from collections import deque
from itertools import islice
from math import log1p
from statistics import median

from .audio import WINDOW_US
from .media import SECOND


def unit(value):
    return max(0., min(1., value))


def describe(row, before, after):
    reference = [item for item in before if item["coverage"] >= .5]
    usable = row["coverage"] >= .5 and len(reference) >= 2
    if not usable:
        return None
    rms = row["rms"]
    floor = median(item["rms"] for item in reference)
    flux = median(item["flux"] for item in reference)
    previous_silence = sum(item["silence"] for item in reference[-3:]) / min(3, len(reference))
    growth = unit(log1p(rms / max(.008, floor)) - .70)
    if rms < .006:
        growth = 0.
    onset = unit((row["onset"] - .4 * median(item["onset"] for item in reference)) / max(.02, floor))
    texture = unit((row["flux"] - flux) / .35) if rms >= .012 else 0.
    following = [item["rms"] for item in after if item["coverage"] >= .5]
    sustained = unit((median(following) - floor) / max(.018, 1.35 * floor)) if following else 0.
    rise = sustained * (.5 + .5 * growth)
    impact = (.55 * onset + .25 * texture + .20 * growth) * min(1., rms / .025)
    release = unit(previous_silence - .5) * 2 * max(impact, rise)
    transition = (.65 * texture + .35 * growth) * max(onset, sustained)
    modulation = unit((max(item["rms"] for item in reference[-4:]) - min(item["rms"] for item in reference[-4:]))
                      / max(.015, 1.5 * floor)) * min(1., rms / .035)
    return {"time_s": (row["bin"] + .5) * WINDOW_US / SECOND, "coverage": row["coverage"],
            "transient": impact, "rise": rise, "post_silence": release, "texture_change": transition,
            "energy_modulation": modulation, "strength": max(impact, rise, release, transition)}


def stream(rows):
    """Describe audio without crossing a missing-bin gap or keeping a full track in memory."""
    rows = iter(rows)
    behind = deque(maxlen=8)
    ahead = deque(islice(rows, 3))

    def local(current):
        if behind and behind[-1]["bin"] != current["bin"] - 1:
            behind.clear()
        following = []
        for item in ahead:
            if item["bin"] != current["bin"] + len(following) + 1:
                break
            following.append(item)
        cue = describe(current, list(behind), following)
        behind.append(current)
        return cue

    for row in rows:
        current = ahead.popleft()
        cue = local(current)
        if cue is not None:
            yield cue
        ahead.append(row)
    while ahead:
        cue = local(ahead.popleft())
        if cue is not None:
            yield cue


def nearby(connection, job, time_s, seconds=1.):
    center = int(time_s * SECOND / WINDOW_US)
    radius = round(seconds * SECOND / WINDOW_US)
    rows = connection.execute("""SELECT * FROM audio WHERE job=? AND bin BETWEEN ? AND ? ORDER BY bin""",
                              (job, center - radius - 8, center + radius + 2))
    choices = [cue for cue in stream(rows) if abs(cue["time_s"] - time_s) <= seconds]
    return max(choices, key=lambda cue: (cue["strength"], -abs(cue["time_s"] - time_s)), default=None)
