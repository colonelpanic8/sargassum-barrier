"""Arrange surveyed relief, imagery and mapped features around the modelled reach for the 3D viewer.

Scenery only. The simulation keeps its uniform depth and nothing here feeds a calculation.
"""

import argparse
import base64
import io
import json
import math
import zlib
from pathlib import Path

import numpy as np
import rasterio
from affine import Affine
from PIL import Image
from pyproj import Transformer
from rasterio.features import rasterize
from scipy import ndimage
from scipy.spatial import KDTree
from shapely import contains_xy
from shapely.geometry import LineString, MultiPoint, shape

from .bed import PROJECT, UTM, Bed, soundings
from .observations import laser_fixes
from .scene import SATELLITE
from .simulate import CONFIG, reach
from .survey import MAIN, read_marks, surface_fixes

FEATURES = Path("data/site/features-osm.geojson")
RELIEF = Path("data/site/copernicus-glo30.tif")
COVER = Path("data/site/benthic-cover-conabio.geojson")
CONTOURS = Path("data/site/media-luna-2025-contours.geojson")
LABELS = Path("data/site/media-luna-2025-labels.csv")
OUTPUT = Path("reports/assets/site.js")
# Local metres along the reach chord and toward shore.
ALONG = (-800.0, 900.0)
SHOREWARD = (-620.0, 900.0)
STEP = 4.0
IMAGE_STEP = 5.0
COVER_STEP = 2.0
SURVEYED, FILLED, LAND, OFFSHORE, SOUNDED = range(5)
# Distance over which the 2025 survey's departure from the older bed fades out.
FADE_M = 40.0
# Display groups for the seabed shader: sand, algae, reef rock, octocoral hardground.
GROUPS = {1: 0, 2: 1, 3: 1, 4: 1, 5: 2, 6: 2, 9: 2, 7: 3, 8: 3}
ROADS = {
    "trunk": 14.0,
    "trunk_link": 7.0,
    "tertiary": 7.0,
    "residential": 5.5,
    "service": 4.0,
    "track": 3.0,
}
STOREY_M = 3.1
HEIGHTS = {"hotel": 10.0, "apartments": 10.0, "hut": 3.0, "roof": 3.0, "bungalow": 3.6}
BACK = Transformer.from_crs(UTM, "EPSG:4326", always_xy=True)


class Frame:
    """Reach metres [along the chord, shoreward] against UTM 16N."""

    def __init__(self, origin: tuple[float, float], grid_bearing_deg: float):
        self.origin = origin
        bearing = math.radians(grid_bearing_deg)
        self.s, self.c = math.sin(bearing), math.cos(bearing)

    def local(self, easting, northing):
        dx, dy = np.asarray(easting) - self.origin[0], np.asarray(northing) - self.origin[1]
        return dx * self.s + dy * self.c, -dx * self.c + dy * self.s

    def utm(self, x, y):
        x, y = np.asarray(x), np.asarray(y)
        return (
            self.origin[0] + x * self.s - y * self.c,
            self.origin[1] + x * self.c + y * self.s,
        )

    def from_lonlat(self, lon, lat):
        return self.local(*PROJECT.transform(lon, lat))


def _axis(limits: tuple[float, float], step: float) -> np.ndarray:
    return np.arange(limits[0], limits[1] + step / 2, step)


def _sample(values: np.ndarray, transform: Affine, east, north) -> tuple[np.ndarray, np.ndarray]:
    """Bilinear average of the finite pixels around each point, and the weight they carried."""
    cols = (east - transform.c) / transform.a - 0.5
    rows = (north - transform.f) / transform.e - 0.5
    known = np.isfinite(values)
    at = [rows, cols]
    weight = ndimage.map_coordinates(known.astype(float), at, order=1, cval=0.0)
    total = ndimage.map_coordinates(np.where(known, values, 0.0), at, order=1, cval=0.0)
    with np.errstate(invalid="ignore", divide="ignore"):
        return total / weight, weight


def _coast(frame: Frame, features: list[dict]) -> tuple[list[np.ndarray], KDTree, np.ndarray]:
    lines, points, tangents = [], [], []
    for feature in features:
        if feature["properties"].get("natural") != "coastline":
            continue
        line = np.column_stack(frame.from_lonlat(*np.array(feature["geometry"]["coordinates"]).T))
        lines.append(line)
        for a, b in zip(line, line[1:]):
            length = float(np.hypot(*(b - a)))
            if length:
                n = max(1, math.ceil(length / 2.0))
                t = (np.arange(n) + 0.5) / n
                points.append(a + t[:, None] * (b - a))
                tangents.append(np.repeat([(b - a) / length], n, axis=0))
    if not lines:
        raise ValueError("No coastline in the mapped features")
    return lines, KDTree(np.vstack(points)), np.vstack(tangents)


def sounded(frame: Frame, x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Heights between the 2025 survey contours, NaN outside their footprint.

    Each cell takes its nearest contour and the nearer of the adjacent levels, weighted by
    distance. Hilltops and hollows can be off by up to one contour interval.
    """
    collection = json.loads(CONTOURS.read_text())
    points: dict[float, list[np.ndarray]] = {}
    for feature in collection["features"]:
        line = LineString(feature["geometry"]["coordinates"]).segmentize(2.0)
        xy = np.column_stack(frame.local(*np.array(line.coords).T))
        points.setdefault(feature["properties"]["level_m"], []).append(xy)
    levels = sorted(points)
    trees = {z: KDTree(np.vstack(points[z])) for z in levels}
    every = np.vstack([np.vstack(v) for v in points.values()])
    level = np.concatenate([np.full(sum(map(len, points[z])), z) for z in points])
    cells = np.column_stack([x.ravel(), y.ravel()])
    near, index = KDTree(every).query(cells)
    first = level[index]
    other = np.full(len(cells), np.nan)
    apart = np.full(len(cells), np.inf)
    interval = float(np.median(np.diff(levels)))
    for z in levels:
        here = first == z
        for step in (-interval, interval):
            tree = trees.get(round((z + step) / interval) * interval)
            if tree is None or not here.any():
                continue
            d, _ = tree.query(cells[here])
            closer = d < apart[here]
            rows = np.flatnonzero(here)[closer]
            apart[rows], other[rows] = d[closer], z + step
    height = np.where(np.isfinite(other), first + (other - first) * near / (near + apart), first)
    hull = MultiPoint(every).convex_hull
    inside = contains_xy(hull, cells[:, 0], cells[:, 1])
    return np.where(inside, height, np.nan).reshape(x.shape)


def terrain(frame: Frame, bed: Bed, features: list[dict]) -> dict:
    """Heights on a regular local grid, with the origin of each value recorded."""
    xs, ys = _axis(ALONG, STEP), _axis(SHOREWARD, STEP)
    x, y = np.meshgrid(xs, ys)
    east, north = frame.utm(x, y)
    z, weight = _sample(bed.z, bed.transform, east, north)
    surveyed = weight > 0.6

    lines, tree, tangents = _coast(frame, features)
    distance, nearest = tree.query(np.column_stack([x.ravel(), y.ravel()]))
    distance = distance.reshape(x.shape)
    offset = np.column_stack([x.ravel(), y.ravel()]) - tree.data[nearest]
    # OpenStreetMap draws coastlines with land on the left.
    left = (tangents[nearest, 0] * offset[:, 1] - tangents[nearest, 1] * offset[:, 0]) > 0
    land = left.reshape(x.shape) & ~surveyed

    kind = np.full(x.shape, FILLED, np.uint8)
    kind[surveyed] = SURVEYED
    kind[land] = LAND
    labels, _ = ndimage.label(kind == FILLED)
    seaward = np.unique(labels[0][labels[0] > 0])
    kind[np.isin(labels, seaward)] = OFFSHORE

    gap, index = ndimage.distance_transform_edt(~surveyed, sampling=STEP, return_indices=True)
    height = np.where(surveyed, z, z[index[0], index[1]])
    # Beyond the optical limit the bed keeps falling. The slope is a drawing convention.
    height = np.where(kind == OFFSHORE, np.maximum(height - 0.07 * gap, -60.0), height)

    with rasterio.open(RELIEF) as source:
        lon, lat = BACK.transform(east, north)
        surface = source.read(1).astype(float)
        ground, _ = _sample(ndimage.gaussian_filter(surface, 1.0), source.transform, lon, lat)
    # The surface model includes roofs and canopy. Keep a muted relief and a beach ramp.
    ground = np.clip(0.5 * np.nan_to_num(ground), 0.6, 7.0)
    height = np.where(kind == LAND, np.minimum(ground, 0.25 + 0.09 * distance), height)

    # Relax each unsurveyed pocket between its surveyed rim and the shoreline.
    pocket = kind == FILLED
    fixed = np.where(kind == LAND, 0.0, height)
    for _ in range(400):
        padded = np.pad(fixed, 1, mode="edge")
        mean = (padded[:-2, 1:-1] + padded[2:, 1:-1] + padded[1:-1, :-2] + padded[1:-1, 2:]) / 4
        fixed = np.where(pocket, mean, fixed)
    height = np.where(pocket, np.minimum(fixed, -0.05), height)
    deep = kind == OFFSHORE
    height = np.where(deep, ndimage.gaussian_filter(height, 2.0), height)

    # The 2025 echo-sounded contours take precedence wherever they reach.
    survey = sounded(frame, x, y)
    inside = np.isfinite(survey) & (kind != LAND)
    gap, index = ndimage.distance_transform_edt(~inside, sampling=STEP, return_indices=True)
    edge = np.where(inside, survey, 0.0)[index[0], index[1]]
    shift = np.where(inside, survey - height, 0.0)[index[0], index[1]]
    blended = height + shift * np.exp(-gap / FADE_M)
    blended = np.where(deep, np.minimum(blended, edge - 0.07 * gap), blended)
    height = np.where(kind == LAND, height, np.minimum(np.where(inside, survey, blended), -0.05))
    kind[inside] = SOUNDED
    return {"xs": xs, "ys": ys, "height": height, "kind": kind, "coast": lines}


def imagery(frame: Frame) -> Image.Image:
    xs, ys = _axis(ALONG, IMAGE_STEP), _axis(SHOREWARD, IMAGE_STEP)
    x, y = np.meshgrid(xs, ys[::-1])
    east, north = frame.utm(x, y)
    with rasterio.open(SATELLITE) as source:
        bands = [
            _sample(band.astype(float), source.transform, east, north)[0] for band in source.read()
        ]
    return Image.fromarray(np.clip(np.nan_to_num(np.dstack(bands)), 0, 255).astype(np.uint8))


def cover(frame: Frame) -> tuple[np.ndarray, np.ndarray, dict[int, str]]:
    """Mapped benthic classes on the height grid, and smoothed display weights at finer spacing."""
    records = json.loads(COVER.read_text())["features"]
    names = {f["properties"]["Class_ID"]: f["properties"]["Class_Name"] for f in records}
    forward = Affine(frame.s, frame.c, 0, -frame.c, frame.s, 0) * Affine.translation(
        -frame.origin[0], -frame.origin[1]
    )

    def shapes():
        for feature in records:
            polygon = shape(feature["geometry"])
            for part in getattr(polygon, "geoms", [polygon]):
                rings = []
                for ring in [part.exterior, *part.interiors]:
                    lon, lat = np.array(ring.coords).T[:2]
                    rings.append(
                        [forward * p for p in zip(*PROJECT.transform(lon, lat), strict=True)]
                    )
                yield (
                    {"type": "Polygon", "coordinates": rings},
                    feature["properties"]["Class_ID"],
                )

    def grid(step: float) -> np.ndarray:
        xs, ys = _axis(ALONG, step), _axis(SHOREWARD, step)
        cells = Affine(step, 0, xs[0] - step / 2, 0, step, ys[0] - step / 2)
        return rasterize(shapes(), (len(ys), len(xs)), transform=cells, dtype=np.uint8)

    fine = grid(COVER_STEP)
    weights = np.zeros((*fine.shape, 4), np.uint8)
    for group in range(4):
        member = np.isin(fine, [k for k, v in GROUPS.items() if v == group]).astype(float)
        weights[..., group] = np.round(255 * ndimage.gaussian_filter(member, 1.2))
    return grid(STEP), weights, names


def _pack(values: np.ndarray) -> str:
    return base64.b64encode(zlib.compress(np.ascontiguousarray(values).tobytes(), 9)).decode()


def _flat(points) -> list[float]:
    return [round(float(v), 1) for p in points for v in p]


def _inside(points, margin: float = 0.0) -> bool:
    x, y = np.asarray(points).T[:2]
    return bool(
        ((x > ALONG[0] - margin) & (x < ALONG[1] + margin)).any()
        and ((y > SHOREWARD[0] - margin) & (y < SHOREWARD[1] + margin)).any()
    )


def _number(text: str | None) -> float | None:
    try:
        return float(str(text).split()[0])
    except (ValueError, IndexError):
        return None


def mapped(frame: Frame, features: list[dict]) -> dict:
    result: dict[str, list] = {
        k: [] for k in ("buildings", "roads", "paths", "pools", "beach", "trees", "places")
    }
    for feature in features:
        tags, geometry = feature["properties"], feature["geometry"]
        coordinates = np.array(
            geometry["coordinates"][0] if geometry["type"] == "Polygon" else geometry["coordinates"]
        ).reshape(-1, 2)
        points = np.column_stack(frame.from_lonlat(*coordinates.T))
        if not _inside(points):
            continue
        if "building" in tags:
            levels = _number(tags.get("building:levels"))
            height = _number(tags.get("height")) or (
                levels * STOREY_M + 0.6 if levels else HEIGHTS.get(tags["building"], 5.5)
            )
            result["buildings"].append([round(height, 1), *_flat(points[:-1])])
        elif "highway" in tags:
            width = ROADS.get(tags["highway"])
            result["roads" if width else "paths"].append([width or 1.5, *_flat(points)])
        elif tags.get("leisure") == "swimming_pool":
            result["pools"].append(_flat(points[:-1]))
        elif tags.get("natural") == "beach":
            result["beach"].append(_flat(points[:-1]))
        elif tags.get("natural") == "tree":
            result["trees"].extend(_flat(points))
        elif geometry["type"] == "Point" and tags.get("name"):
            rank = 1 if "place" in tags else 2 if tags.get("tourism") == "attraction" else 3
            name = tags.get("name:en") or tags["name"]
            if name == "Bahia Media Luna":
                name = "Half Moon Bay"
            result["places"].append([name, rank, *_flat(points)])
    return result


def _geographic(frame: Frame) -> list[float]:
    """Least-squares plane from local metres to longitude and latitude, with its worst error."""
    x, y = np.meshgrid(np.linspace(*ALONG, 9), np.linspace(*SHOREWARD, 9))
    lon, lat = BACK.transform(*frame.utm(x.ravel(), y.ravel()))
    design = np.column_stack([np.ones(x.size), x.ravel(), y.ravel()])
    fit = [np.linalg.lstsq(design, target, rcond=None)[0] for target in (lon, lat)]
    error = max(
        float(np.abs(design @ f - target).max()) for f, target in zip(fit, (lon, lat), strict=True)
    )
    if error * 111_000 > 0.5:
        raise ValueError("The site is too large for a planar longitude and latitude readout")
    return [float(v) for f in fit for v in f]


def bundle() -> dict:
    span = json.loads(CONFIG.read_text())["spacing_m"]
    place = reach(span)
    frame = Frame(tuple(place["origin_utm16n_m"]), place["grid_bearing_deg"])
    bed = Bed()
    marks = read_marks()
    features = json.loads(FEATURES.read_text())
    relief = terrain(frame, bed, features["features"])
    classes, weights, names = cover(frame)
    picture = io.BytesIO()
    imagery(frame).save(picture, "PNG", optimize=True)

    routes = []
    for mark in marks:
        if not mark.is_point:
            main = mark.layer == MAIN and mark.label == "Main Barrier"
            routes.append(
                {
                    "name": mark.label or "Extension",
                    "role": "main" if main else "auxiliary" if mark.label else "extension",
                    "xy": _flat(np.column_stack(frame.local(*np.array(mark.xy).T))),
                }
            )
    fixes = []
    for fix in surface_fixes(marks, bed):
        x, y = frame.local(fix.easting_m, fix.northing_m)
        fixes.append(
            [fix.label, fix.role, round(float(x), 1), round(float(y), 1), fix.satellite_depth_m]
        )
    echo = []
    for row in soundings(bed):
        x, y = frame.local(row["easting_m"], row["northing_m"])
        if _inside([[x, y]]):
            echo += [round(float(x), 1), round(float(y), 1), round(row["sounding_z_m"], 2)]
    laser = []
    for row in laser_fixes():
        x, y = frame.local(row["easting_m"], row["northing_m"])
        if _inside([[x, y]]):
            laser += [round(float(x), 1), round(float(y), 1), round(row["z_m"], 2)]

    kind = relief["kind"]
    return {
        "frame": {
            "origin_utm16n_m": place["origin_utm16n_m"],
            "grid_bearing_deg": place["grid_bearing_deg"],
            "start_chainage_m": place["start_chainage_m"],
            "geographic": _geographic(frame),
        },
        "grid": {
            "x0": ALONG[0],
            "y0": SHOREWARD[0],
            "step": STEP,
            "nx": len(relief["xs"]),
            "ny": len(relief["ys"]),
            "height_cm": _pack(np.round(relief["height"] * 100).astype("<i2")),
            "kind": _pack(kind),
            "cover": _pack(classes),
            "surveyed_fraction": round(float((kind == SURVEYED).mean()), 4),
            "sounded_fraction": round(float((kind == SOUNDED).mean()), 4),
        },
        "image": "data:image/png;base64," + base64.b64encode(picture.getvalue()).decode(),
        "cover": {
            "step": COVER_STEP,
            "nx": weights.shape[1],
            "ny": weights.shape[0],
            "weights": _pack(weights),
            "names": {str(k): v for k, v in sorted(names.items())},
        },
        "coast": [_flat(line) for line in relief["coast"] if _inside(line, 400)],
        **mapped(frame, features["features"]),
        "routes": routes,
        "fixes": fixes,
        "echo": echo,
        "laser": laser,
        "osm_base": features["osm_base"],
    }


def render(output: Path = OUTPUT) -> Path:
    data = json.dumps(bundle(), allow_nan=False, separators=(",", ":"))
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(f"const barrierSite = {data};\n", encoding="utf-8")
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    print(render(parser.parse_args().output))


if __name__ == "__main__":
    main()
