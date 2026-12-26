"""Check the page's live code on whole movements: rest, reach, pause, and the way back.

    python -m holdon.live

Uses only the people the network was trained on, so these figures say whether the live code does what the study
assumed. They are not a second test on new people. The recordings stop at the part, so the way back is the same path
played in reverse. The page remembers where the hand set off from. Here that spot is moved 12 cm, because nobody goes
back to exactly the same point.
"""
import json
import os
import subprocess

import numpy as np

from . import score, study

ROOT = os.path.join(os.path.dirname(__file__), "..")
HALF = 0.05         # boxes about 10 cm wide
SHIFT = 0.12


def main():
    dev = [r for r in study.load()[0] if r.source != "sheet"]
    model = json.load(open(os.path.join(ROOT, "site", "model.json")))
    result = {}
    for kind in ("bins", "table"):
        for wrong in (False, True):
            rng = np.random.default_rng(5)
            jobs = []
            for r in (r for r in dev if r.source == kind):
                other = int(rng.choice([i for i in range(len(r.targets)) if i != r.goal]))
                a = rng.uniform(0, 2 * np.pi)
                jobs.append({"xy": r.xy.tolist(), "places": r.targets.tolist(), "goal": r.goal, "touch": r.touch, "next": other,
                             "allowed": other if wrong else r.goal, "shift": [SHIFT * np.cos(a), SHIFT * np.sin(a)]})
            row = {"reaches": len(jobs)}
            for home in (True, False):
                r = subprocess.run(["node", os.path.join(ROOT, "tests", "live.mjs")], capture_output=True, text=True, check=True,
                                   input=json.dumps({"model": model, "reaches": jobs, "half": HALF, "home": home}))
                got = json.loads(r.stdout)
                if home:
                    row["touch_noticed"] = float(np.mean([g["touched"] for g in got]))
                    row["beeped_going"] = float(np.mean([g["lead"] is not None for g in got]))
                    if wrong:
                        row["in_time"] = float(np.mean([(g["lead"] or 0) >= score.STOP + score.DELAY - 1e-6 for g in got]))
                row["beeped_coming_back" + ("" if home else "_without_home")] = float(np.mean([g["back"] for g in got]))
            result[f"{kind}, {'wrong' if wrong else 'right'} part"] = row
            print(kind, "wrong" if wrong else "right", {k: round(v, 3) for k, v in row.items()})
    with open(os.path.join(ROOT, "data", "results", "live.json"), "w") as f:
        json.dump(result, f, indent=1)


if __name__ == "__main__":
    main()
