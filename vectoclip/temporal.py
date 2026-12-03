"""Small-luma motion features and adaptive frame selection."""
import numpy as np


def motion_features(previous, current):
    if previous is None:
        return 0.0, 0.0, 0.0
    # Compare a common cropped region over ±2 thumbnail pixels. The shift
    # improvement estimates camera translation; residual change is a cue.
    core = current[2:-2, 2:-2]
    height, width = core.shape
    delta = float(np.abs(core - previous[2:-2, 2:-2]).mean() / 255)
    if delta < 0.012:
        return delta, delta, 0.0
    residual = min(delta, *(float(np.abs(
        core - previous[y:y + height, x:x + width]).mean() / 255)
        for y in (0, 2, 4) for x in (0, 2, 4) if (x, y) != (2, 2)))
    return delta, residual, delta - residual


def is_cut(delta, residual, age, threshold):
    return age >= 300_000 and delta >= threshold and residual >= threshold * 0.80


def sampling_gap(config, motion, delta=0.):
    interval = config["interval_us"]
    if config.get("sampling_policy") == "ambiguity" and (
            .55 * config["cut_threshold"] <= delta < config["cut_threshold"] or
            .025 <= motion < .045):
        return config["min_interval_us"]
    if motion >= 0.045:
        return max(config["min_interval_us"], interval // 2)
    return interval
