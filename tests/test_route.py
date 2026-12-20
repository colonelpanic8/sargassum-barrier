import json

import numpy as np
import pytest

from barrier import replay, route
from barrier.simulate import case_config


@pytest.fixture(scope="module")
def short():
    return route.simulate(case_config("case1"), warmup=3, duration=1)


def test_rule_repeats_the_pilot_pattern_from_the_route_midpoint():
    cfg = case_config("case1")
    path = route.course(cfg)
    legs = route.layout(cfg, path)
    assert [leg["id"] for leg in legs] == [f"O{i:02d}" for i in range(1, 28)] + [
        f"I{i:02d}" for i in range(1, 8)
    ]
    middle = len(path["rest"]) // 2
    assert {(leg["node"] - middle) % 25 for leg in legs} == {0}
    assert {middle - 50, middle, middle + 50} <= {leg["node"] for leg in legs}
    for leg in legs:
        gap = leg["anchor"] - path["rest"][leg["node"]]
        assert np.hypot(*gap) == pytest.approx(cfg["horizontal_offset_m"])
        assert np.sign(gap[1]) == leg["sign"]
        assert 4 < leg["depth_m"] < 12
        assert leg["depth_source"] == "2025 echo sounding at anchor"


def test_listed_legs_replace_the_rule(tmp_path, monkeypatch):
    plan = json.loads(route.CONFIG.read_text())
    plan["moorings"] = [
        {"id": "north", "side": "offshore", "chainage_m": 400.2, "rope_m": 30, "offset_m": 24},
        {"id": "south", "side": "inshore", "chainage_m": 120.0},
    ]
    source = tmp_path / "route.json"
    source.write_text(json.dumps(plan))
    monkeypatch.setattr(route, "CONFIG", source)
    cfg = case_config("case1")
    legs = route.layout(cfg, route.course(cfg))
    assert [(leg["id"], leg["rope_m"], leg["offset_m"]) for leg in legs] == [
        ("north", 30, 24),
        ("south", cfg["rope_m"], cfg["horizontal_offset_m"]),
    ]
    assert abs(legs[0]["chainage_m"] - 400.2) <= plan["node_spacing_m"] / 2


def test_each_leg_keeps_its_own_bed_and_buoy(short):
    legs = short["route"]["legs"]
    assert len(short["frames"]) == 25 and len(legs) == 34
    for frame in short["frames"]:
        boom = np.array(frame["boom"])
        assert np.isfinite(boom).all() and len(boom) == 671
        for leg, line in zip(legs, frame["lines"], strict=True):
            nodes = np.array(line["nodes"])
            assert nodes[0, 2] == pytest.approx(-leg["depth_m"], abs=0.002)
            assert nodes[:, 2].min() > -leg["depth_m"] - 0.05
            assert line["bridle_upper"][0][:2] == frame["boom"][leg["node"]][:2]


def test_section_reads_as_a_pilot_case(short, tmp_path):
    cut = route.section(short)
    path = tmp_path / "case1.json"
    path.write_text(json.dumps(cut))
    case = replay._read_case(path)
    frame = case["frames"][0]
    assert [line["id"] for line in frame["lines"]] == ["O1", "O2", "O3", "O4", "O5", "I1"]
    assert [p[0] for p in frame["boom"]] == list(range(101))
    assert len(frame["route"]["lines"]) == 28
    first = case["route"]["section_first_node"]
    assert np.allclose(frame["route"]["boom"][first], frame["boom"][0], atol=0.006)
