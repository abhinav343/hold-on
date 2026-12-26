"""The one-time scoring of the held-back people, and the files the web page needs."""
from __future__ import annotations

import hashlib
import json
import os
import time
from concurrent.futures import ProcessPoolExecutor

import numpy as np

from . import data, features, models, score
from .study import MAIN, RESULTS, ROOT, RULE_NAMES, Set, load, out_of_fold, show, summary, with_end

CHOSEN = "Small network"
SITE = os.path.join(ROOT, "site")
PICTURES = [2, 5, 10, 15, 30]           # pictures a second
DELAYS = [0.1, 0.3, 0.5, 1.0]           # seconds from the hand moving to the sound


def slow_fold(job):
    """Train on full-speed video, then predict as if the camera were slower."""
    import torch
    torch.set_num_threads(1)
    full, slow, held = job
    m = models.fit(CHOSEN, [f for f, h in zip(full.feats, held) if not h], full.goals[~held])
    return np.flatnonzero(held), [models.predict(m, [f for f, h in zip(s.feats, held) if h]) for s in slow]


def export(model: models.Scorer, level: float) -> dict:
    layers = [m for m in ([model.head] if not hasattr(model.head, "children") or not list(model.head.children())
                          else model.head) if hasattr(m, "weight")]
    tidy = lambda x: np.round(x.detach().numpy().astype(float), 5).tolist()
    return {"features": features.NAMES, "columns": model.columns, "level": round(level, 4),
            "mean": tidy(model.mean), "std": tidy(model.std),
            "layers": [{"w": tidy(m.weight), "b": tidy(m.bias)} for m in layers]}


def difference(a: np.ndarray, b: np.ndarray, people: np.ndarray) -> dict:
    lo, hi = score.interval(a - b, people)
    return {"value": float((a - b).mean()), "low": lo, "high": hi}


def run_final():
    started = time.time()
    out = os.path.join(RESULTS, "final.json")
    if os.path.exists(out):
        raise SystemExit("The held-back people have been scored already. Delete data/results/final.json to redo it.")
    dev, test, dropped = load()
    dev_main = [r for r in dev if r.source in MAIN]
    test_main = [r for r in test if r.source in MAIN]
    sheet = [r for r in dev + test if r.source == "sheet"]
    d, h = Set(dev_main), Set(test_main)
    views = {v: (Set(dev_main, view=v), Set(test_main, view=v)) for v in ("front", "3d")}
    names = RULE_NAMES + ["Logistic model", CHOSEN]
    slow_dev = [Set(dev_main, every=1 / f) for f in PICTURES]
    slow_test = [Set(test_main, every=1 / f) for f in PICTURES]

    from .study import folds
    with ProcessPoolExecutor(3) as pool:
        oof = out_of_fold(names, d, pool)
        oof_view = {v: out_of_fold([CHOSEN], a, pool)[CHOSEN] for v, (a, _) in views.items()}
        oof_slow = [[None] * len(d.goals) for _ in PICTURES]
        for idx, sets in pool.map(slow_fold, [(d, slow_dev, f) for f in folds(d.people)]):
            for s, probs in enumerate(sets):
                for i, p in zip(idx, probs):
                    oof_slow[s][i] = p

    fitted = {n: models.fit(n, d.feats, d.goals) for n in names}
    levels = {n: score.threshold_for(oof[n], d.goals) for n in names}
    probs = {n: models.predict(m, h.feats) for n, m in fitted.items()}
    rows = {n: summary(probs[n], h, levels[n]) for n in names}

    seen = {}
    for v, (a, b) in views.items():
        p, level = models.predict(models.fit(CHOSEN, a.feats, a.goals), b.feats), score.threshold_for(oof_view[v], d.goals)
        rows[f"{CHOSEN}, {v}"] = summary(p, b, level)
        seen[v] = score.per_reach(with_end(p), b.times, b.goals, level)

    best = max(RULE_NAMES, key=lambda n: summary(oof[n], d, levels[n])["in_time"]["value"])
    mine = score.per_reach(with_end(probs[CHOSEN]), h.times, h.goals, levels[CHOSEN])
    rule = score.per_reach(with_end(probs[best]), h.times, h.goals, levels[best])

    s = Set(sheet)
    on_sheet = {n: score.halfway_right(models.predict(fitted[n], s.feats), s.done, s.goals) for n in names}
    best_half = max(RULE_NAMES, key=lambda n: score.halfway_right(oof[n], d.done, d.goals).mean())

    speed = []
    for f, full, ds, hs in zip(PICTURES, oof_slow, slow_dev, slow_test):
        level = score.threshold_for(full, ds.goals)
        p = with_end(models.predict(fitted[CHOSEN], hs.feats))
        for delay in DELAYS:
            r = score.per_reach(p, hs.times, hs.goals, level, score.STOP + delay)
            speed.append({"pictures": f, "delay": delay, "in_time": float(r["in_time"].mean()),
                          "false_alarms": float(r["false"].mean())})

    trade = {}
    for n in [best, CHOSEN]:
        trade[n] = []
        for rate in [.005, .01, .02, .03, .05, .08, .12, .2]:
            r = score.per_reach(with_end(probs[n]), h.times, h.goals, score.threshold_for(oof[n], d.goals, rate))
            trade[n].append({"aim": rate, "false_alarms": float(r["false"].mean()), "in_time": float(r["in_time"].mean())})

    by_set = {k: {"reaches": int((h.source == k).sum()), "people": len(set(h.people[h.source == k])),
                  "in_time": float(mine["in_time"][h.source == k].mean()),
                  "false_alarms": float(mine["false"][h.source == k].mean()),
                  "rule_in_time": float(rule["in_time"][h.source == k].mean()),
                  "median_seconds": float(np.median([t[-1] for t, x in zip(h.times, h.source) if x == k]))}
              for k in MAIN}

    # Every pair of (reach, place that should have been next), to see what makes a warning possible.
    pairs = []
    for r, p, t in zip(test_main, with_end(probs[CHOSEN]), h.times):
        lead = score.warnings(p, t, r.goal, levels[CHOSEN])
        others = [k for k in range(len(r.targets)) if k != r.goal]
        for k, x in zip(others, lead):
            pairs.append((np.linalg.norm(r.targets3[k] - r.targets3[r.goal]), t[-1], x >= score.STOP + score.DELAY - 1e-9, 1 / len(others)))
    pairs = np.array(pairs, float)

    def split(column, edges):
        rows = []
        for lo, hi in zip(edges, edges[1:]):
            m = (pairs[:, column] >= lo) & (pairs[:, column] < hi)
            rows.append({"from": lo, "to": hi if hi < 9 else None, "in_time": float(np.average(pairs[m, 2], weights=pairs[m, 3])),
                         "reach_share": float(pairs[m, 3].sum() / pairs[:, 3].sum())})
        return rows

    claims = {
        "1 learning beats the best rule": difference(mine["in_time"], rule["in_time"], h.people),
        "2 it carries over": difference(on_sheet[CHOSEN], on_sheet[best_half], s.people),
        "3 above beats in front": difference(mine["in_time"], seen["front"]["in_time"], h.people),
        "4 slow looking fails": next(x for x in speed if x["pictures"] == 2 and x["delay"] == 1.0),
        "5 false alarms stay put": rows[CHOSEN]["false_alarms"],
        "6 nearly every mistake is caught before the touch": rows[CHOSEN]["at_all"],
    }
    c = list(claims.values())
    passed = [c[0]["low"] > 0, c[1]["low"] > 0, c[2]["low"] > 0, c[3]["in_time"] < .02, c[4]["high"] < .10, c[5]["low"] > .90]
    plan = open(os.path.join(ROOT, "docs", "plan.md"), "rb").read().replace(b"\r\n", b"\n")
    result = {
        "plan_sha256": hashlib.sha256(plan).hexdigest(),
        "counts": {"dev": {"reaches": len(d.goals), "people": len(set(d.people))},
                   "held_back": {"reaches": len(h.goals), "people": len(set(h.people))},
                   "sheet": {"reaches": len(s.goals), "people": len(set(s.people))}, "left_out": dropped},
        "best_rule": best, "best_rule_halfway": best_half, "chosen": CHOSEN, "methods": rows, "by_set": by_set,
        "sheet_halfway": {n: float(v.mean()) for n, v in on_sheet.items()},
        "sheet_seconds": float(np.median([t[-1] for t in s.times])),
        "speed": speed, "trade": trade, "by_gap_m": split(0, [0, .15, .3, .45, 99]), "by_seconds": split(1, [0, .5, .75, 1.0, 99]),
        "claims": {k: {**v, "passed": bool(ok)} for (k, v), ok in zip(claims.items(), passed)},
    }
    os.makedirs(RESULTS, exist_ok=True)
    json.dump(result, open(out, "w"), indent=1)

    model = export(fitted[CHOSEN], levels[CHOSEN])
    json.dump(model, open(os.path.join(SITE, "model.json"), "w"), separators=(",", ":"))
    # Replays for the page: picked by a fixed random draw from the held-back people, not by how well they went.
    pick = np.random.default_rng(12).permutation(len(test_main))[:40]
    json.dump([{"set": r.source, "goal": r.goal, "touch": r.touch,
                "places": np.round(r.targets, 4).tolist(), "xy": np.round(r.xy[: r.touch + 1], 4).tolist()}
               for r in (test_main[i] for i in pick)], open(os.path.join(SITE, "replays.json"), "w"), separators=(",", ":"))

    show(f"Held-back people ({len(h.goals)} reaches, {len(set(h.people))} people)", rows)
    for k, v in result["claims"].items():
        print(("PASS  " if v["passed"] else "FAIL  ") + k, {a: round(b, 3) for a, b in v.items() if a != "passed"})
    print(json.dumps(by_set), json.dumps(result["sheet_halfway"]), sep="\n")
    print(f"{time.time() - started:.0f} s")
