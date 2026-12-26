"""Turn the two public datasets into one simple list of reaches.

A reach is one hand movement towards one of several places. Every reach has:
  xy       hand position per frame, as a camera above the table would see it (T x 2)
  targets  the places the hand could be going (K x 2)
  goal     which one it really went to
  touch    the frame where it arrived
Both datasets are brought to 30 frames a second.
"""
from __future__ import annotations

import csv
import glob
import os
import re
from collections import defaultdict
from dataclasses import dataclass

import numpy as np

FPS = 30
RAW = os.path.join(os.path.dirname(__file__), "..", "data", "raw")

TOUCH_M = 0.04          # gear train: "arrived" = within 4 cm of where the hand ended up
MIN_FRAMES = 6
MIN_REACH_M = 0.15      # shorter than this is not a reach
MIN_GAP_M = 0.08        # table set: two places closer than this count as one
LAYOUT_NOISE_M = 0.02   # table set: places are known only roughly
MAX_STEP_M = 0.35       # a jump this big between two frames is a tracking glitch
CAMERA_TILT = np.radians(17)
ABOVE = (0.0, -1.05, 0.35)     # the table top is near z = -0.65


@dataclass
class Reach:
    source: str         # "bins", "table" or "sheet"
    person: str
    xy: np.ndarray
    targets: np.ndarray
    goal: int
    touch: int
    xyz: np.ndarray | None = None           # the same in metres, where depth was recorded
    targets3: np.ndarray | None = None

    def seen(self, view: str) -> tuple[np.ndarray, np.ndarray]:
        """Hand and places as seen from "above", from the "front", or in "3d"."""
        if view == "above":
            return self.xy, self.targets
        change = from_front if view == "front" else np.asarray
        return change(self.xyz), change(self.targets3)


def layout_scale(targets: np.ndarray) -> float:
    gaps = np.linalg.norm(targets[:, None] - targets[None], axis=2)
    return float(np.median(gaps[np.triu_indices(len(targets), 1)]))


def from_front(p: np.ndarray) -> np.ndarray:
    """What the original camera saw: in front of the person, tilted 17 degrees down.

    Points are x right, y towards the camera, z up. Pictures are x right, y down.
    """
    p = np.asarray(p, float)
    x, depth, z = p[..., 0], -p[..., 1], p[..., 2]
    forward = depth * np.cos(CAMERA_TILT) - z * np.sin(CAMERA_TILT)
    up = depth * np.sin(CAMERA_TILT) + z * np.cos(CAMERA_TILT)
    return np.stack([x / forward, -up / forward], axis=-1)


def from_above(p: np.ndarray) -> np.ndarray:
    """What a camera 1 m above the middle of the table would see. Higher points look bigger, as in a real picture."""
    p = np.asarray(p, float)
    below = ABOVE[2] - p[..., 2]
    return np.stack([(p[..., 0] - ABOVE[0]) / below, -(p[..., 1] - ABOVE[1]) / below], axis=-1)


def first_true(mask: np.ndarray) -> int:
    return int(np.argmax(mask)) if mask.any() else -1


def thin_out(points: np.ndarray, keep: int, gap: float) -> list[int]:
    """Drop places that sit too close to another one. The real goal is always kept."""
    chosen = [keep]
    for i in range(len(points)):
        if i != keep and all(np.linalg.norm(points[i] - points[j]) >= gap for j in chosen):
            chosen.append(i)
    return sorted(chosen)


def load_gear_train(raw: str = RAW, seed: int = 0) -> tuple[list[Reach], dict]:
    base = os.path.join(raw, "ha4m", "Data")
    with open(os.path.join(base, "extra_info.csv")) as f:
        info = {int(r[0]): (r[1], int(r[2]), int(r[3])) for r in csv.reader(f)}
    bins = np.loadtxt(os.path.join(base, "Targets", "Target_locations_container.csv"), delimiter=",")
    dropped: dict[str, int] = defaultdict(int)
    out: list[Reach] = []

    tracks: dict[str, dict[int, np.ndarray]] = {"Container": {}, "Table": {}}
    for kind in tracks:
        for path in sorted(glob.glob(os.path.join(base, kind, "*.csv"))):
            n = int(re.search(r"(\d+)\.csv$", path).group(1))
            hand = np.atleast_2d(np.loadtxt(path, delimiter=","))[:, 9:12]
            if len(hand) < MIN_FRAMES:
                dropped["too few frames"] += 1
            elif np.linalg.norm(hand[-1] - hand[0]) < MIN_REACH_M:
                dropped["hardly moved"] += 1
            elif np.linalg.norm(np.diff(hand, axis=0), axis=1).max() > MAX_STEP_M:
                dropped["tracking jump"] += 1
            else:
                tracks[kind][n] = hand

    by_recording = defaultdict(list)
    for n in tracks["Table"]:
        by_recording[info[n][0]].append(n)

    for kind, items in tracks.items():
        for n, hand in items.items():
            recording, action, _ = info[n]
            if kind == "Container":
                places, goal = bins, action - 1
            else:
                same = by_recording[recording]
                ends = np.array([tracks["Table"][m][-1] for m in same])
                keep = thin_out(ends, same.index(n), MIN_GAP_M)
                if len(keep) < 3:
                    dropped["fewer than 3 places"] += 1
                    continue
                noise = np.random.default_rng([seed, n]).normal(0, LAYOUT_NOISE_M, (len(keep), 3))
                places, goal = ends[keep] + noise, keep.index(same.index(n))
            touch = first_true(np.linalg.norm(hand - hand[-1], axis=1) <= TOUCH_M)
            if touch < MIN_FRAMES - 1:
                dropped["arrived at once"] += 1
                continue
            out.append(Reach("bins" if kind == "Container" else "table", recording[:6],
                             from_above(hand), from_above(places), goal, touch, hand, places))
    return out, dict(dropped)


SHEET = ["pt_left", "pt_right", "st_left", "st_top", "st_right", "pt_start"]


def sheet_places(raw: str = RAW) -> tuple[np.ndarray, np.ndarray]:
    """Centres and radii (mm) of the printed circles, in the dataset's own coordinates."""
    import xml.etree.ElementTree as ET
    root = ET.parse(os.path.join(raw, "dresden", "bids", "code", "experiment_sheet.svg")).getroot()
    circles, corner = {}, None
    for e in root.iter():
        a = e.attrib
        if e.tag.endswith("}circle"):
            circles[a["id"]] = (float(a["cx"]), -float(a["cy"]), float(a["r"]))
        elif e.tag.endswith("}rect") and a.get("id") == "mk_tr":
            corner = (float(a["x"]) + float(a["width"]) / 2, -(float(a["y"]) + float(a["height"]) / 2))
    centres = np.array([[circles[k][0] - corner[0], circles[k][1] - corner[1]] for k in SHEET])
    return centres, np.array([circles[k][2] for k in SHEET])


def load_sheet(raw: str = RAW) -> tuple[list[Reach], dict]:
    centres, radii = sheet_places(raw)
    # Pictures have y pointing down, so flip it here once.
    flip = np.array([1.0, -1.0])
    dropped: dict[str, int] = defaultdict(int)
    out: list[Reach] = []
    for path in sorted(glob.glob(os.path.join(raw, "dresden", "bids", "sub-*", "motion", "*_motion.tsv"))):
        with open(path) as f:
            rows = list(csv.DictReader(f, delimiter="\t"))
        segments: dict[tuple, list] = defaultdict(list)
        for r in rows:
            if r["ctarget"] in SHEET[:5]:
                segments[(r["part"], r["unique_trial_id"], r["ctarget"])].append(
                    (float(r["time"]), float(r["SensorID_0_x"]), float(r["SensorID_0_y"])))
        for (person, _, name), seg in segments.items():
            a = np.array(seg)
            goal = SHEET.index(name)
            t = np.arange(a[0, 0], a[-1, 0], 1 / FPS)
            if len(t) < MIN_FRAMES:
                dropped["too few frames"] += 1
                continue
            xy = np.stack([np.interp(t, a[:, 0], a[:, i]) for i in (1, 2)], axis=1)
            moving = np.linalg.norm(xy - xy[0], axis=1) > 10       # 1 cm
            start = max(first_true(moving) - 1, 0)
            xy = xy[start:]
            touch = first_true(np.linalg.norm(xy - centres[goal], axis=1) <= radii[goal])
            if touch < MIN_FRAMES - 1:
                dropped["arrived at once"] += 1
                continue
            # The place the hand is leaving is not somewhere it can be going.
            here = int(np.argmin(np.linalg.norm(centres - xy[0], axis=1)))
            keep = [k for k in range(len(SHEET)) if k != here or k == goal]
            out.append(Reach("sheet", "D" + person, xy * flip, centres[keep] * flip,
                             keep.index(goal), touch))
    return out, dict(dropped)


def split_people(reaches: list[Reach], test_share: float = 1 / 3, seed: int = 2026) -> tuple[list, list]:
    """Hold back a third of the people in each dataset. Nobody appears on both sides."""
    groups = defaultdict(set)
    for r in reaches:
        groups[r.source].add(r.person)
    held = set()
    rng = np.random.default_rng(seed)
    for source in sorted(groups):
        people = sorted(groups[source])
        rng.shuffle(people)
        held |= set(people[: round(len(people) * test_share)])
    return [r for r in reaches if r.person not in held], [r for r in reaches if r.person in held]
