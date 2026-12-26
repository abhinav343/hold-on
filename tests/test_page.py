"""Every figure on the page and in the README has to match the results file."""
import json
import os
import re

ROOT = os.path.join(os.path.dirname(__file__), "..")
RESULTS = json.load(open(os.path.join(ROOT, "data", "results", "final.json")))


def look_up(key):
    if key.startswith("speed."):
        _, pictures, delay = key.split(".", 2)
        return next(r["in_time"] for r in RESULTS["speed"] if r["pictures"] == int(pictures) and r["delay"] == float(delay))
    at = RESULTS
    for part in key.split("."):
        at = at[part]
    return at


def test_page_figures_match_the_results():
    page = open(os.path.join(ROOT, "site", "index.html"), encoding="utf-8").read()
    found = re.findall(r'data-from="([^"]+)">([^<]+)<', page)
    assert len(found) > 20
    for key, shown in found:
        value = look_up(key)
        assert shown == (f"{100 * value:.0f}%" if "%" in shown else str(value)), key


def test_bar_lengths_match_their_labels():
    page = open(os.path.join(ROOT, "site", "index.html"), encoding="utf-8").read()
    bars = re.findall(r'--v:([\d.]+)"><i></i><b data-from="([^"]+)"', page)
    assert len(bars) == 12
    for length, key in bars:
        assert abs(float(length) - 100 * look_up(key)) < .06, key


def test_readme_table_matches_the_results():
    readme = open(os.path.join(ROOT, "README.md"), encoding="utf-8").read().replace("**", "")
    names = {"Closest part": "Closest place", "Where the hand is heading": "Where it is heading",
             "Direction since the start": "Direction since the start", "Logistic model": "Logistic model",
             "Small network (on the page)": "Small network"}
    for shown, name in names.items():
        m = RESULTS["methods"][name]
        a, b = m["in_time"], m["false_alarms"]["value"]
        row = f"| {shown} | {100 * a['value']:.0f}% | {100 * a['low']:.0f}% to {100 * a['high']:.0f}% | {100 * b:.0f}% |"
        assert row in readme, row


def test_plan_is_the_one_written_before_scoring():
    import hashlib
    plan = open(os.path.join(ROOT, "docs", "plan.md"), "rb").read().replace(b"\r\n", b"\n")
    assert hashlib.sha256(plan).hexdigest() == RESULTS["plan_sha256"]


def test_way_back_figures_match():
    live = json.load(open(os.path.join(ROOT, "data", "results", "live.json")))
    bins, table = live["bins, right part"], live["table, right part"]
    now = f"{100 * bins['beeped_coming_back']:.0f}% of them with bins and {100 * table['beeped_coming_back']:.0f}% on the table"
    before = f"{100 * bins['beeped_coming_back_without_home']:.0f}% and {100 * table['beeped_coming_back_without_home']:.0f}%"
    readme = " ".join(open(os.path.join(ROOT, "README.md"), encoding="utf-8").read().split())
    assert now in readme and before in readme
    assert now in open(os.path.join(ROOT, "site", "index.html"), encoding="utf-8").read()
