"""The page runs its own copy of the predictor. These tests run that copy in Node and compare."""
import json
import os
import shutil
import subprocess

import numpy as np
import pytest

from holdon import data, features, models
from holdon.final import export

HERE = os.path.dirname(__file__)
pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="needs Node")


def node(job):
    r = subprocess.run(["node", os.path.join(HERE, "browser.mjs")], input=json.dumps(job), capture_output=True, text=True, check=True)
    return json.loads(r.stdout)


def wobbly(rng, places, goal, n=24):
    s = np.linspace(0, 1, n)[:, None]
    ease = 10 * s**3 - 15 * s**4 + 6 * s**5
    return rng.normal(0, 3, (1, 2)) + ease * places[goal] + rng.normal(0, .15, (n, 2))


def test_page_and_python_agree():
    rng = np.random.default_rng(3)
    layouts = [rng.uniform(-9, 9, (k, 2)) for k in (3, 4, 6, 9)]
    paths = [wobbly(rng, q, 1) for q in layouts]
    times = [np.cumsum(rng.uniform(.015, .09, len(p))) for p in paths]      # real cameras are uneven
    feats = [features.features(t, p, q, data.layout_scale(q)) for t, p, q in zip(times, paths, layouts)]
    net = models.fit("Small network", feats, np.ones(4, int), epochs=3)
    job = {"kind": "numbers", "model": export(net, .9),
           "reaches": [{"t": t.tolist(), "xy": p.tolist(), "places": q.tolist()} for t, p, q in zip(times, paths, layouts)]}
    for theirs, f, p in zip(node(job), feats, models.predict(net, feats)):
        np.testing.assert_allclose(theirs["rows"], f, atol=1e-6)
        np.testing.assert_allclose(theirs["probs"], p, atol=2e-3)       # the page's weights are rounded


BOXES = [dict(x=x, y=0, w=80, h=80) for x in (0, 250, 500)]


def reach_to(x, y, start=(290, 460), seconds=.8, wait=.5):
    """Rest, reach smoothly, then rest at the end. 30 pictures a second."""
    n, w = int(seconds * 30), int(wait * 30)
    s = np.concatenate([np.zeros(w), np.linspace(0, 1, n), np.ones(w)])
    ease = 10 * s**3 - 15 * s**4 + 6 * s**5
    p = np.array(start) + ease[:, None] * (np.array([x, y]) - start)
    return [[round(i / 30, 4), *map(float, q)] for i, q in enumerate(p)]


@pytest.fixture(scope="module")
def shipped():
    path = os.path.join(HERE, "..", "site", "model.json")
    if not os.path.exists(path):
        pytest.skip("run the final study first")
    return json.load(open(path))


def watch(model, path, allowed):
    return node({"kind": "watch", "model": model, "boxes": BOXES, "path": path, "allowed": allowed})


def test_reach_for_the_wrong_box_beeps_before_the_touch(shipped):
    log = watch(shipped, reach_to(540, 40), allowed=0)
    assert [e["what"] for e in log] == ["alarm", "touch"]
    assert log[0]["box"] == log[1]["box"] == 2 and not log[1]["right"] and log[1]["spare"] > 0


def test_reach_for_the_right_box_is_quiet(shipped):
    log = watch(shipped, reach_to(540, 40), allowed=2)
    assert [e["what"] for e in log] == ["touch"] and log[0]["right"]


def test_stopping_halfway_counts_as_stopping(shipped):
    path = reach_to(540, 40, seconds=1.0)
    turn = next(i for i, (_, x, y) in enumerate(path) if y < 200)
    held = path[:turn] + [[path[i][0], *path[turn][1:]] for i in range(turn, len(path))]
    log = watch(shipped, held, allowed=0)
    assert [e["what"] for e in log] == ["alarm", "stopped"]


def test_passing_over_a_box_is_not_touching_it(shipped):
    # Straight across the middle box to the far one, without slowing down.
    log = watch(shipped, reach_to(540, 40, start=(20, 300), seconds=.7), allowed=2)
    assert [e["box"] for e in log if e["what"] == "touch"] == [2]


def test_a_lost_hand_starts_again(shipped):
    path = reach_to(540, 40)
    gap = [p for p in path[:22]] + [[p[0] + 2, *p[1:]] for p in path[-12:]]
    assert not [e for e in watch(shipped, gap, allowed=0) if e["what"] == "stopped"]


def test_going_back_to_where_the_hand_set_off_is_quiet(shipped):
    # Fetch the far box, then go back past the others, one of which is next.
    out = reach_to(540, 40, start=(60, 460))
    back = [[out[-1][0] + (i + 1) / 30, *p[1:]] for i, p in enumerate(reversed(out))]
    path = out + back
    log = watch(shipped, path, allowed=2)
    assert [e["what"] for e in log] == ["touch"]


def test_a_hand_lost_on_the_way_still_counts_when_it_arrives(shipped):
    path = reach_to(540, 40)
    seen = [p for p in path if p[0] < .75] + [[p[0] + .3, *p[1:]] for p in path if p[0] > 1.25]
    assert max(b[0] - a[0] for a, b in zip(seen, seen[1:])) > .4        # long enough to start again
    assert [(e["what"], e["box"]) for e in watch(shipped, seen, allowed=2)] == [("touch", 2)]
    assert [(e["what"], e["right"]) for e in watch(shipped, seen, allowed=0) if e["what"] == "touch"] == [("touch", False)]


def test_a_hand_that_starts_in_a_box_has_not_touched_it(shipped):
    assert watch(shipped, [[i / 30, 540, 40] for i in range(60)], allowed=2) == []
