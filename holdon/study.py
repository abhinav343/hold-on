"""Run the study.

  python -m holdon.study dev     compare models on the development people only
  python -m holdon.study final   fit the chosen model, freeze it, and score the held-back people once
"""
from __future__ import annotations

import json
import os
import pickle
import sys
import time
from concurrent.futures import ProcessPoolExecutor

import numpy as np

from . import data, features, models, score

ROOT = os.path.join(os.path.dirname(__file__), "..")
RESULTS = os.path.join(ROOT, "data", "results")
RULE_NAMES = list(models.RULES)
MAIN = ("bins", "table")


class Set:
    """Reaches ready for the models. Only frames up to the touch are ever used."""

    def __init__(self, reaches: list[data.Reach], view: str = "above", every: float | None = None, phase=None):
        self.goals = np.array([r.goal for r in reaches])
        self.people = np.array([r.person for r in reaches])
        self.source = np.array([r.source for r in reaches])
        self.times, self.feats, self.done = [], [], []
        for n, r in enumerate(reaches):
            p, q = r.seen(view)
            p = p[: r.touch + 1]
            t = np.arange(len(p)) / data.FPS
            s = data.layout_scale(q)
            if every:                               # a slower camera: keep one frame every so often
                offset = np.random.default_rng([7, n]).uniform(0, every)
                ticks = np.arange(offset, t[-1] + 1e-9, every)
                keep = np.unique(np.concatenate([[0], np.round(ticks * data.FPS).astype(int)]))
                keep = keep[keep < len(t)]
            else:
                keep = np.arange(len(t))
            self.feats.append(features.features(t[keep], p[keep], q, s))
            self.times.append(np.append(t[keep], t[-1]))      # last entry is the touch itself
            away = np.linalg.norm(p[keep] - q[r.goal], axis=1)
            start, end = np.linalg.norm(p[0] - q[r.goal]), np.linalg.norm(p[-1] - q[r.goal])
            self.done.append((start - away) / max(start - end, 1e-9))

    def pick(self, mask: np.ndarray) -> "Set":
        out = object.__new__(Set)
        i = np.flatnonzero(mask)
        for k in ("goals", "people", "source"):
            setattr(out, k, getattr(self, k)[i])
        for k in ("times", "feats", "done"):
            setattr(out, k, [getattr(self, k)[j] for j in i])
        return out


def with_end(probs: list) -> list:
    """Repeat the last guess at the touch, so lead times are measured to the touch."""
    return [np.vstack([p, p[-1:]]) for p in probs]


def load():
    """Read the raw files once, then keep a copy in data/build."""
    kept = os.path.join(ROOT, "data", "build", "reaches.pkl")
    if os.path.exists(kept) and os.path.getmtime(kept) > os.path.getmtime(data.__file__):
        reaches, dropped = pickle.load(open(kept, "rb"))
    else:
        a, da = data.load_gear_train()
        b, db = data.load_sheet()
        reaches, dropped = a + b, {"gear train": da, "sheet": db}
        os.makedirs(os.path.dirname(kept), exist_ok=True)
        pickle.dump((reaches, dropped), open(kept, "wb"))
    return *data.split_people(reaches), dropped


def folds(people: np.ndarray, k: int = 5, seed: int = 1) -> list[np.ndarray]:
    names = np.random.default_rng(seed).permutation(np.unique(people))
    return [np.isin(people, names[i::k]) for i in range(k)]


def _one_fold(job):
    import torch
    torch.set_num_threads(1)
    name, s, held, seed = job
    m = models.fit(name, [f for f, h in zip(s.feats, held) if not h], s.goals[~held], seed)
    return name, np.flatnonzero(held), models.predict(m, [f for f, h in zip(s.feats, held) if h])


def out_of_fold(names: list[str], s: Set, pool, seed: int = 0) -> dict[str, list]:
    out = {n: [None] * len(s.goals) for n in names}
    for name, idx, probs in pool.map(_one_fold, [(n, s, h, seed) for n in names for h in folds(s.people)]):
        for i, p in zip(idx, probs):
            out[name][i] = p
    return out


def summary(probs: list, s: Set, level: float, need: float = score.STOP + score.DELAY) -> dict:
    r = score.per_reach(with_end(probs), s.times, s.goals, level, need)
    right = score.halfway_right(probs, s.done, s.goals)
    row = {}
    for key, v in {"false_alarms": r["false"], "in_time": r["in_time"], "at_all": r["at_all"], "halfway_right": right}.items():
        lo, hi = score.interval(v, s.people)
        row[key] = {"value": float(v.mean()), "low": lo, "high": hi}
    row["median_lead"] = float(np.median(r["lead"]))
    row["level"] = level
    return row


def show(title: str, rows: dict):
    print(f"\n{title}\n{'':28}{'in time':>9}{'95%':>14}{'false':>8}{'half right':>12}{'lead s':>8}{'level':>7}")
    for n, r in rows.items():
        t = r["in_time"]
        print(f"{n:28}{t['value']:9.1%}{t['low']:8.1%}-{t['high']:.1%}{r['false_alarms']['value']:8.1%}"
              f"{r['halfway_right']['value']:12.1%}{r['median_lead']:8.2f}{r['level']:7.2f}")


def run_dev():
    started = time.time()
    dev, _, _ = load()
    dev = [r for r in dev if r.source in MAIN]
    main = Set(dev)
    names = list(models.SPECS)
    with ProcessPoolExecutor(3) as pool:
        oof = out_of_fold(names, main, pool)
        other = {v: out_of_fold(["Small network"], Set(dev, view=v), pool)["Small network"] for v in ("front", "3d")}
    rows = {n: summary(p, main, score.threshold_for(p, main.goals)) for n, p in oof.items()}
    for v, p in other.items():
        rows[f"Small network, {v}"] = summary(p, main, score.threshold_for(p, main.goals))
    show(f"Development people only ({len(main.goals)} reaches, {len(set(main.people))} people)", rows)
    need = score.STOP + score.DELAY
    print("\nBest possible (knows the goal at frame 0):", f"{np.mean([t[-1] >= need for t in main.times]):.1%}")
    print(f"{time.time() - started:.0f} s")
    return rows


if __name__ == "__main__":
    if sys.argv[1:] == ["dev"]:
        rows = run_dev()
        os.makedirs(RESULTS, exist_ok=True)
        json.dump(rows, open(os.path.join(RESULTS, "dev.json"), "w"), indent=1)
    elif sys.argv[1:] == ["final"]:
        from .final import run_final
        run_final()
    else:
        sys.exit(__doc__)
