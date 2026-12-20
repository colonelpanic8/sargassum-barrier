"""Scenery for the 3D viewer stays tied to the reach and the surveyed depths."""

import base64
import csv
import zlib

import numpy as np
import pytest

from barrier import site_view
from barrier.site_view import FILLED, LAND, OFFSHORE, SOUNDED, SURVEYED, Frame


@pytest.fixture(scope="module")
def data():
    return site_view.bundle()


def grid(data, name, dtype):
    g = data["grid"]
    raw = zlib.decompress(base64.b64decode(g[name]))
    return np.frombuffer(raw, dtype).reshape(g["ny"], g["nx"])


def test_reach_frame_round_trip():
    frame = Frame((468240.699, 2256023.762), 37.45534)
    assert np.allclose(frame.local(*frame.utm(100.0, -20.0)), (100.0, -20.0))
    # Seaward bearing is the chord bearing plus 90 degrees, so shoreward points north-west.
    east, north = frame.utm(0.0, 10.0)
    assert east < frame.origin[0] and north > frame.origin[1]


def test_the_2025_survey_sets_the_bed_on_its_contours(data):
    frame = Frame(tuple(data["frame"]["origin_utm16n_m"]), data["frame"]["grid_bearing_deg"])
    g = data["grid"]
    height = grid(data, "height_cm", "<i2") / 100
    kind = grid(data, "kind", np.uint8)
    row = round(-g["y0"] / g["step"])
    for station in (0, 25, 50, 75, 100):
        assert kind[row, round((station - g["x0"]) / g["step"])] == SOUNDED
    checked = 0
    with site_view.LABELS.open(newline="") as handle:
        for label in csv.DictReader(handle):
            x, y = frame.local(float(label["easting_m"]), float(label["northing_m"]))
            r, c = round((y - g["y0"]) / g["step"]), round((x - g["x0"]) / g["step"])
            level = float(label["level_m"])
            if level < 0 and 0 <= r < g["ny"] and 0 <= c < g["nx"] and kind[r, c] == SOUNDED:
                checked += 1
                # A 4 m cell centre can sit a little way up or down the slope from the label.
                assert height[r, c] == pytest.approx(level, abs=1.0)
    assert checked > 100


def test_every_cell_records_where_its_height_came_from(data):
    height = grid(data, "height_cm", "<i2") / 100
    kind = grid(data, "kind", np.uint8)
    assert set(np.unique(kind)) == {SURVEYED, FILLED, LAND, OFFSHORE, SOUNDED}
    assert (height[kind == LAND] > 0).all()
    assert (height[kind != LAND] < 0).all()
    # Shore is on the positive side of the reach and open water on the other.
    assert (kind[-1] == LAND).mean() > 0.9
    assert (kind[0] == OFFSHORE).mean() > 0.9
    assert data["grid"]["surveyed_fraction"] == pytest.approx((kind == SURVEYED).mean(), abs=1e-4)
    assert data["grid"]["sounded_fraction"] == pytest.approx((kind == SOUNDED).mean(), abs=1e-4)


def test_cover_classes_only_where_the_bed_is_not_land(data):
    cover = grid(data, "cover", np.uint8)
    kind = grid(data, "kind", np.uint8)
    assert set(np.unique(cover)) - {0} <= {int(k) for k in data["cover"]["names"]}
    # The cover map and the satellite depths share their imagery.
    assert (cover[kind == SURVEYED] > 0).mean() > 0.9
    assert (cover[kind == LAND] > 0).mean() < 0.02


def test_position_readout_matches_the_projection(data):
    frame = Frame(tuple(data["frame"]["origin_utm16n_m"]), data["frame"]["grid_bearing_deg"])
    a, bx, by, c, dx, dy = data["frame"]["geographic"]
    lon, lat = site_view.BACK.transform(*frame.utm(-700.0, 800.0))
    assert a + bx * -700 + by * 800 == pytest.approx(lon, abs=5e-6)
    assert c + dx * -700 + dy * 800 == pytest.approx(lat, abs=5e-6)
