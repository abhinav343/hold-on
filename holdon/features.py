"""What the predictor looks at. Uses only the past, so it can run live.

Every number is about one possible place, and is measured in "layout units" (the typical gap between
two places), so it means the same on a big bench or a small desk. Turning the picture round or
flipping it changes nothing. site/predict.js repeats this file line for line; a test keeps them equal.
"""
from __future__ import annotations

import numpy as np

WINDOW = 0.1        # seconds used to measure the hand's velocity
STILL = 0.15        # layout units a second; slower than this has no direction
NAMES = [
    "distance", "heading", "path so far", "progress", "miss", "closing speed", "first distance",
    "distance vs nearest", "heading vs best other", "path vs best other", "miss vs best other",
    "speed", "slowing", "moved", "time",
]


def velocity(t: np.ndarray, p: np.ndarray, i: int) -> np.ndarray:
    if i == 0:
        return np.zeros(p.shape[1])
    j = i - 1
    while j > 0 and t[i] - t[j - 1] <= WINDOW + 1e-6:
        j -= 1
    return (p[i] - p[j]) / (t[i] - t[j])


def _versus_others(x: np.ndarray, best) -> np.ndarray:
    """Each value minus the best value among the other places."""
    out = np.empty_like(x)
    for k in range(len(x)):
        out[k] = x[k] - best(np.delete(x, k))
    return out


def features(t: np.ndarray, p: np.ndarray, targets: np.ndarray, scale: float) -> np.ndarray:
    """Return frames x places x features. Works in 2D or 3D."""
    t = np.asarray(t, float)
    p, q = np.asarray(p, float) / scale, np.asarray(targets, float) / scale
    out = np.zeros((len(p), len(q), len(NAMES)))
    first = np.linalg.norm(q - p[0], axis=1)
    peak = 0.0
    for i in range(len(p)):
        v = velocity(t, p, i)
        speed = float(np.linalg.norm(v))
        peak = max(peak, speed)
        gap = q - p[i]
        dist = np.linalg.norm(gap, axis=1)
        safe = np.maximum(dist, 1e-6)
        moving = speed > STILL
        along = gap @ v / speed if moving else np.zeros(len(q))
        heading = along / safe
        miss = np.where(along > 0, np.sqrt(np.maximum(dist**2 - along**2, 0)), dist)
        step = p[i] - p[0]
        moved = float(np.linalg.norm(step))
        path = (q - p[0]) @ step / (moved * np.maximum(first, 1e-6)) if moved > 0.02 else np.zeros(len(q))
        out[i] = np.stack([
            dist, heading, path,
            np.clip(1 - dist / np.maximum(first, 1e-6), -2, 1),
            miss, heading * speed, first,
            dist - dist.min(),
            _versus_others(heading, np.max), _versus_others(path, np.max), _versus_others(miss, np.min),
            np.full(len(q), speed), np.full(len(q), speed / peak if peak > 0 else 0.0),
            np.full(len(q), moved), np.full(len(q), t[i] - t[0]),
        ], axis=1)
    return np.clip(out, -10, 10)
