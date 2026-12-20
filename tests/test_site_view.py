"""Scenery for the 3D viewer stays tied to the reach and the surveyed depths."""

import base64
import zlib

import numpy as np
import pytest

from barrier import site_view
from barrier.bed import Bed
from barrier.site_view import FILLED, LAND, OFFSHORE, SURVEYED, Frame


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


def test_surveyed_cells_keep_the_raster_depths(data):
    frame = Frame(tuple(data["frame"]["origin_utm16n_m"]), data["frame"]["grid_bearing_deg"])
    g, bed = data["grid"], Bed()
    height = grid(data, "height_cm", "<i2") / 100
    kind = grid(data, "kind", np.uint8)
    row = round(-g["y0"] / g["step"])
    for station in (0, 25, 50, 75, 100):
        col = round((station - g["x0"]) / g["step"])
        assert kind[row, col] == SURVEYED
        # Bilinear resampling stays within a neighbouring pixel's difference.
        assert -height[row, col] == pytest.approx(bed.depth(*frame.utm(station, 0.0)), abs=0.25)


def test_every_cell_records_where_its_height_came_from(data):
    height = grid(data, "height_cm", "<i2") / 100
    kind = grid(data, "kind", np.uint8)
    assert set(np.unique(kind)) == {SURVEYED, FILLED, LAND, OFFSHORE}
    assert (height[kind == LAND] > 0).all()
    assert (height[kind != LAND] < 0).all()
    # Shore is on the positive side of the reach and open water on the other.
    assert (kind[-1] == LAND).mean() > 0.9
    assert (kind[0] == OFFSHORE).mean() > 0.9
    assert data["grid"]["surveyed_fraction"] == pytest.approx((kind == SURVEYED).mean(), abs=1e-4)


def test_cover_classes_only_where_the_bed_is_not_land(data):
    cover = grid(data, "cover", np.uint8)
    kind = grid(data, "kind", np.uint8)
    assert set(np.unique(cover)) - {0} <= {int(k) for k in data["cover"]["names"]}
    assert (cover[kind == SURVEYED] > 0).mean() > 0.95
    assert (cover[kind == LAND] > 0).mean() < 0.02


def test_position_readout_matches_the_projection(data):
    frame = Frame(tuple(data["frame"]["origin_utm16n_m"]), data["frame"]["grid_bearing_deg"])
    a, bx, by, c, dx, dy = data["frame"]["geographic"]
    lon, lat = site_view.BACK.transform(*frame.utm(-700.0, 800.0))
    assert a + bx * -700 + by * 800 == pytest.approx(lon, abs=5e-6)
    assert c + dx * -700 + dy * 800 == pytest.approx(lat, abs=5e-6)
