import csv
import gzip
import json

import numpy as np
import pytest

from barrier import failure
from barrier.history import ForceHistory
from barrier.mooring import IDS
from barrier.simulate import FPS, case_config, simulate
from barrier.three_view import RELEASES


def test_anchor_lets_go_at_first_passage_and_stays_released():
    rule = {"anchor_N": 12000.0, "armed_s": 0.5}
    loads = ForceHistory(3, 10 * FPS)
    result = simulate(case_config("case1"), warmup=20, duration=3, history=loads, failure=rule)
    pull = np.hypot(loads.anchor[:, :, 0], loads.anchor[:, :, 1])
    events = result["failure"]["releases"]
    assert events and len({e["line"] for e in events}) == len(events)
    first = events[0]
    step, leg = round(first["t_s"] * loads.hz), IDS.index(first["line"])
    armed = round(rule["armed_s"] * loads.hz)
    assert (pull[armed:step] < rule["anchor_N"]).all()
    assert first["resultant_N"] >= rule["anchor_N"]
    assert pull[step, leg] == pytest.approx(first["resultant_N"], abs=0.06)
    assert pull[step + 24 :, leg].max() < 0.1 * rule["anchor_N"]

    site = result["frames"][0]["lines"][leg]["nodes"][0]
    for frame in result["frames"]:
        line = frame["lines"][leg]
        if frame["t_s"] <= first["t_s"]:
            assert "anchor_site" not in line and line["nodes"][0] == site
        else:
            assert line["anchor_site"] == site
    assert result["frames"][-1]["lines"][leg]["nodes"][0] != site


def test_no_rule_leaves_the_fixed_anchor_run_unmarked():
    result = simulate(case_config("case1"), warmup=1, duration=1)
    assert "failure" not in result
    assert all("anchor_site" not in line for f in result["frames"] for line in f["lines"])


@pytest.mark.parametrize("rule", [{"anchor_N": 0.0, "armed_s": 0}, {"anchor_N": 1, "armed_s": -1}])
def test_rejects_meaningless_release_rules(rule):
    with pytest.raises(ValueError, match="release load"):
        simulate(case_config("case1"), warmup=1, duration=1, failure=rule)


def test_archived_clips_agree_with_their_tables():
    with (RELEASES / "releases.csv").open(newline="") as stream:
        table = list(csv.DictReader(stream))
    with (RELEASES / "summary.csv").open(newline="") as stream:
        summary = {row["scenario"]: row for row in csv.DictReader(stream)}
    assert set(summary) == {*failure.regular(), *failure.seas()}
    level = failure.law()["anchor_N"]
    for slug, row in summary.items():
        clip = json.loads(gzip.decompress((RELEASES / f"{slug}.json.gz").read_bytes()))
        record = clip["failure"]
        events = record["releases"]
        assert record["anchor_N"] == level == float(row["release_N"])
        assert [(e["line"], e["t_s"]) for e in events] == [
            (r["line"], float(r["t_s"])) for r in table if r["scenario"] == slug
        ]
        assert events == sorted(events, key=lambda e: e["t_s"])
        assert len(events) == int(row["released"]) <= len(IDS)
        frames = clip["frames"]
        assert frames[-1]["t_s"] == float(row["clip_s"])
        for event in events:
            assert event["resultant_N"] >= level
            assert 0 <= event["t_s"] <= frames[-1]["t_s"]
            assert event["record_s"] - event["t_s"] == pytest.approx(float(row["record_start_s"]))
            leg = IDS.index(event["line"])
            # The frame at the release instant still shows the chain attached.
            n = next(i for i, f in enumerate(frames) if f["t_s"] > event["t_s"])
            assert "anchor_site" not in frames[n - 1]["lines"][leg]
            assert frames[n]["lines"][leg]["anchor_site"] == frames[0]["lines"][leg]["nodes"][0]
