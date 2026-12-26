"""Scoring. Would the warning have come in time, and how often would it have been wrong?

Nobody in the data was told to grab the wrong thing. So each reach is used twice:
  - pretend the place it went to was the right one: any alarm is a false alarm
  - pretend each other place was the right one: now the same reach is a mistake, and an alarm is wanted
"""
from __future__ import annotations

import numpy as np

STOP = 0.25         # seconds people need to stop a reach after a signal (published: 0.206 to 0.272)
DELAY = 0.10        # seconds from the hand moving to the beep: camera, tracker, sound
FALSE_ALARMS = 0.05


def risk(p: np.ndarray, allowed: int) -> np.ndarray:
    """How sure we are, at each frame, that the hand is going to one particular wrong place."""
    return np.delete(p, allowed, axis=1).max(axis=1)


def correct_peaks(probs: list, goals: np.ndarray) -> np.ndarray:
    return np.array([risk(p, g).max() for p, g in zip(probs, goals)])


def threshold_for(probs: list, goals: np.ndarray, rate: float = FALSE_ALARMS) -> float:
    """The lowest alarm level that keeps false alarms at or under the rate."""
    peaks = np.sort(correct_peaks(probs, goals))
    allowed = int(np.floor(rate * len(peaks)))
    return float(np.nextafter(peaks[len(peaks) - allowed - 1], 2))


def warnings(p: np.ndarray, t: np.ndarray, goal: int, level: float) -> np.ndarray:
    """Seconds between alarm and touch when each other place was the right one (-inf: no alarm)."""
    out = []
    for allowed in range(p.shape[1]):
        if allowed != goal:
            hit = risk(p, allowed) >= level
            out.append(t[-1] - t[np.argmax(hit)] if hit.any() else -np.inf)
    return np.array(out)


def per_reach(probs: list, times: list, goals: np.ndarray, level: float, need: float = STOP + DELAY) -> dict:
    lead = [warnings(p, t, g, level) for p, t, g in zip(probs, times, goals)]
    return {
        "false": (correct_peaks(probs, goals) >= level).astype(float),
        "in_time": np.array([(w >= need - 1e-9).mean() for w in lead]),
        "at_all": np.array([np.isfinite(w).mean() for w in lead]),
        "lead": np.array([np.median(np.where(np.isfinite(w), w, 0)) for w in lead]),
    }


def halfway_right(probs: list, feats_progress: list, goals: np.ndarray, at: float = 0.5) -> np.ndarray:
    """Is the top guess right at the first frame where the hand has covered this share of its reach?"""
    out = []
    for p, done, g in zip(probs, feats_progress, goals):
        i = int(np.argmax(done >= at)) if (done >= at).any() else len(p) - 1
        out.append(float(p[i].argmax() == g))
    return np.array(out)


def interval(values: np.ndarray, people: np.ndarray, n: int = 2000, seed: int = 0) -> tuple[float, float]:
    """95% interval from resampling whole people, because one person's reaches are alike."""
    rng = np.random.default_rng(seed)
    names = np.unique(people)
    total = np.array([values[people == k].sum() for k in names])
    count = np.array([(people == k).sum() for k in names])
    pick = rng.integers(0, len(names), (n, len(names)))
    means = total[pick].sum(1) / count[pick].sum(1)
    return float(np.percentile(means, 2.5)), float(np.percentile(means, 97.5))
