"""The page and the README show what is in the saved results."""
import json
import re

import pytest

from codagent.sim import ROOT


def saved(name):
    path = ROOT / "results" / name
    if not path.exists():
        pytest.skip(f"{name} is not there yet")
    return json.loads(path.read_text(encoding="utf-8"))


def score(calls):
    return f"{sum(not c['problems'] for c in calls)} of {len(calls)}"


def test_the_scores_in_the_readme():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    for name in ("final-spoken.json", "final-typed.json", "round1-typed.json"):
        if (ROOT / "results" / name).exists():
            assert score(saved(name)) in readme


def test_every_call_on_the_page_has_its_sound():
    calls = saved("final-spoken.json")
    page = json.loads((ROOT / "web" / "calls.json").read_text(encoding="utf-8"))
    assert f"{page['spoken']['good']} of {page['spoken']['calls']}" == score(calls)
    assert {c["audio"] for c in page["calls"]} == {f.name for f in (ROOT / "web" / "audio").glob("*.mp3")}
    assert sum(bool(c["problems"]) for c in page["calls"]) == sum(bool(c["problems"]) for c in calls)     # no failed call is left out
    for c in page["calls"]:
        assert all(re.fullmatch(r"\d+(\.\d+)?", str(t["at"])) for t in c["turns"]) and c["turns"][-1]["at"] <= c["seconds"] + 1
