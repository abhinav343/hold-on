import numpy as np
import pytest

from holdon import data, features, score


def straight(goal, targets, n=20, start=(0.0, 0.0)):
    s = np.linspace(0, 1, n)[:, None]
    ease = 10 * s**3 - 15 * s**4 + 6 * s**5
    p = np.array(start) + ease * (np.array(targets[goal]) - np.array(start))
    return np.arange(n) / 30, p


LAYOUT = np.array([[-2.0, 3.0], [0.0, 3.0], [2.0, 3.0]])


def test_features_ignore_turning_flipping_moving_and_zooming():
    t, p = straight(2, LAYOUT)
    a = features.features(t, p, LAYOUT, data.layout_scale(LAYOUT))
    c, s = np.cos(1.1), np.sin(1.1)
    turn = np.array([[c, -s], [s, c]]) @ np.diag([1, -1]) * 7.5
    q = LAYOUT @ turn.T + [40, -9]
    b = features.features(t, p @ turn.T + [40, -9], q, data.layout_scale(q))
    np.testing.assert_allclose(a, b, atol=1e-6)      # a square root near zero turns 1e-16 into 1e-8


def test_features_never_look_ahead():
    t, p = straight(0, LAYOUT)
    full = features.features(t, p, LAYOUT, 1.0)
    for i in (1, 5, 12):
        np.testing.assert_array_equal(full[: i + 1], features.features(t[: i + 1], p[: i + 1], LAYOUT, 1.0))


def test_same_answer_when_places_are_listed_in_another_order():
    t, p = straight(1, LAYOUT)
    order = [2, 0, 1]
    np.testing.assert_allclose(features.features(t, p, LAYOUT, 1.0)[:, order],
                               features.features(t, p, LAYOUT[order], 1.0), atol=1e-12)


def test_heading_points_at_the_goal():
    t, p = straight(2, LAYOUT)
    f = features.features(t, p, LAYOUT, data.layout_scale(LAYOUT))
    assert f[10, :, features.NAMES.index("heading")].argmax() == 2
    assert f[10, 2, features.NAMES.index("miss")] == pytest.approx(0, abs=1e-6)


def test_a_known_reach_scores_as_worked_out_by_hand():
    t = np.array([0.0, 0.1, 0.2, 0.3, 0.4, 0.5])
    # Sure of place 1 from 0.1 s on. The touch is at 0.5 s, so the warning leads by 0.4 s.
    p = np.array([[.34, .33, .33]] + [[.05, .9, .05]] * 5)
    assert score.warnings(p, t, goal=1, level=.8) == pytest.approx([.4, .4])
    r = score.per_reach([p], [t], np.array([1]), .8)
    assert r["in_time"][0] == 1 and r["false"][0] == 0
    assert score.per_reach([p], [t], np.array([1]), .8, need=.45)["in_time"][0] == 0


def test_a_wrong_guess_on_a_correct_reach_is_a_false_alarm():
    t = np.array([0.0, 0.1, 0.2])
    p = np.array([[.4, .6], [.1, .9], [.95, .05]])
    assert score.per_reach([p], [t], np.array([0]), .8)["false"][0] == 1


def test_threshold_keeps_false_alarms_under_the_rate():
    rng = np.random.default_rng(0)
    probs = [rng.dirichlet(np.ones(4), 9) for _ in range(333)]
    goals = rng.integers(0, 4, 333)
    level = score.threshold_for(probs, goals, .05)
    share = (score.correct_peaks(probs, goals) >= level).mean()
    assert .04 < share <= .05


def test_interval_resamples_people_not_reaches():
    people = np.repeat(np.arange(10), 100)
    v = np.repeat(np.arange(10) % 2, 100).astype(float)
    lo, hi = score.interval(v, people)
    assert hi - lo > .4         # 10 people, so wide, however many reaches each did


def test_places_too_close_together_are_merged_but_the_goal_stays():
    pts = np.array([[0, 0, 0], [.05, 0, 0], [1, 0, 0]])
    assert data.thin_out(pts, keep=1, gap=.08) == [1, 2]


@pytest.mark.parametrize("view", [data.from_front, data.from_above])
def test_pictures_put_right_on_the_right(view):
    a, b = view(np.array([[.2, -1.2, -.6], [-.2, -1.2, -.6]]))
    assert a[0] > b[0]


def test_heights_and_depths_land_where_a_camera_would_see_them():
    low, high = data.from_front(np.array([[0, -1.2, -.9], [0, -1.2, -.3]]))
    assert low[1] > high[1]                                   # lower things are lower in the picture
    table, raised = data.from_above(np.array([[.4, -1.05, -.65], [.4, -1.05, -.45]]))
    assert table[0] == pytest.approx(.4) and raised[0] > table[0]     # nearer the lens looks further out
