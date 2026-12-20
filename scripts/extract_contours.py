"""Trace the contours of the August 2025 Media Luna bathymetry plan into UTM 16N.

The plan is a QGIS print with no text layer. Its contour strokes are read from the PDF.
Depth labels are drawn as glyph outlines, so their values come from a reviewed table with
one point on each labelled contour. Unlabelled contours take the level that the labelled
ones imply, rounded to the 0.5 m interval, and are flagged as inferred.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path

import numpy as np
import pymupdf
from scipy.interpolate import LinearNDInterpolator, NearestNDInterpolator
from shapely.geometry import LineString, Point
from shapely.strtree import STRtree

ROOT = Path(__file__).resolve().parents[1]
PLAN = ROOT / "data/incoming/media-luna-somero-2025.pdf"
LABELS = ROOT / "data/site/media-luna-2025-labels.csv"
OUTPUT = ROOT / "data/site/media-luna-2025-contours.geojson"
PLAN_SHA256 = "655c50e7ffb17252fb4c33256d947922e21fb9d8fa8213d638bc1dced686308a"
# Grid cross at E 467850, N 2256500 in page points; 1:1500 on paper.
CROSS = (413.3, 369.8, 467850.0, 2256500.0)
METRES_PER_POINT = 1500 * 0.0254 / 72
CONTOUR = ("s", (0.02, 0.01, 0.01), 0.74)
SIMPLIFY_M = 0.25
SHORTEST_M = 2.0
LABEL_REACH_M = 2.0
INTERVAL_M = 0.5


def utm(x: float, y: float) -> tuple[float, float]:
    px, py, east, north = CROSS
    return east + (x - px) * METRES_PER_POINT, north - (y - py) * METRES_PER_POINT


def _style(drawing: dict) -> tuple:
    colour = tuple(round(c, 2) for c in drawing.get("color") or ())
    return drawing["type"], colour, round(drawing.get("width") or 0, 2)


def traces(plan: Path) -> list[LineString]:
    page = pymupdf.open(plan)[0]
    lines = []
    for drawing in page.get_drawings():
        if _style(drawing) != CONTOUR:
            continue
        run, last = [], None
        for item in drawing["items"]:
            if item[0] not in ("l", "c"):
                continue
            start, end = item[1], item[-1]
            if last is not None and abs(start.x - last.x) + abs(start.y - last.y) > 1e-3:
                lines.append(run)
                run = []
            if not run:
                run.append(utm(start.x, start.y))
            run.append(utm(end.x, end.y))
            last = end
        lines.append(run)
    shapes = (LineString(run).simplify(SIMPLIFY_M) for run in lines if len(run) > 1)
    return [line for line in shapes if line.length >= SHORTEST_M]


def levels(lines: list[LineString], labels: Path) -> tuple[list[float], list[str]]:
    tree = STRtree(lines)
    named: dict[int, set[float]] = {}
    with labels.open(newline="") as handle:
        for row in csv.DictReader(handle):
            point = Point(float(row["easting_m"]), float(row["northing_m"]))
            k = int(tree.query_nearest(point)[0])
            if lines[k].distance(point) > LABEL_REACH_M:
                raise ValueError(f"Label {row['label']} is not on a traced contour")
            named.setdefault(k, set()).add(float(row["level_m"]))
    clash = {k: v for k, v in named.items() if len(v) > 1}
    if clash:
        raise ValueError(f"Contours with conflicting labels: {clash}")
    value = {k: v.pop() for k, v in named.items()}
    points, heights = [], []
    for k, z in value.items():
        coords = lines[k].segmentize(5.0).coords
        points += coords
        heights += [z] * len(coords)
    linear = LinearNDInterpolator(np.array(points), heights)
    nearest = NearestNDInterpolator(np.array(points), heights)
    result, source = [], []
    for k, line in enumerate(lines):
        if k in value:
            result.append(value[k])
            source.append("label")
            continue
        probe = np.array(
            [line.interpolate(t, normalized=True).coords[0] for t in np.linspace(0, 1, 60)]
        )
        z = linear(probe)
        z = z[np.isfinite(z)] if np.isfinite(z).any() else nearest(probe)
        result.append(round(float(np.median(z)) / INTERVAL_M) * INTERVAL_M)
        source.append("inferred")
    return result, source


def neighbours(lines: list[LineString], level: list[float], step: float = 25.0) -> tuple[int, int]:
    """Count normals whose first crossing is one interval away or on the same level."""
    tree = STRtree(lines)
    checks = agree = 0
    for k, line in enumerate(lines):
        for t in np.arange(10.0, line.length - 10.0, step):
            a, b = (
                np.array(line.interpolate(t).coords[0]),
                np.array(line.interpolate(t + 1).coords[0]),
            )
            tangent = (b - a) / max(float(np.hypot(*(b - a))), 1e-9)
            normal = np.array([-tangent[1], tangent[0]])
            for side in (1, -1):
                ray = LineString([a + side * 0.05 * normal, a + side * 40 * normal])
                hits = [
                    (lines[j].distance(Point(*a)), j)
                    for j in tree.query(ray)
                    if j != k and lines[j].intersects(ray)
                ]
                if hits:
                    checks += 1
                    agree += abs(level[min(hits)[1]] - level[k]) in (0.0, INTERVAL_M)
    return agree, checks


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path, nargs="?", default=PLAN)
    parser.add_argument("--labels", type=Path, default=LABELS)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    digest = hashlib.sha256(args.plan.read_bytes()).hexdigest()
    if digest != PLAN_SHA256:
        raise SystemExit(f"Unexpected plan {args.plan}: SHA-256 {digest}")
    lines = traces(args.plan)
    level, source = levels(lines, args.labels)
    agree, checks = neighbours(lines, level)
    features = [
        {
            "type": "Feature",
            "properties": {"level_m": z, "level": how},
            "geometry": {
                "type": "LineString",
                "coordinates": [[round(e, 2), round(n, 2)] for e, n in line.coords],
            },
        }
        for line, z, how in sorted(zip(lines, level, source), key=lambda t: (t[1], t[0].bounds))
    ]
    collection = {
        "type": "FeatureCollection",
        "crs": "EPSG:32616",
        "source": "Batimetría de la Bahía de la Media Luna, Akumal. Plan 1:1500, survey 20 August 2025, "
        "M. en G. Alejandro Bravo Quezada",
        "plan_sha256": digest,
        "vertical": "metres, positive up, relative to mean sea level (NMM) as stated on the plan",
        "neighbour_check": {"agree": agree, "checks": checks},
        "features": features,
    }
    args.output.write_text(json.dumps(collection, separators=(",", ":")) + "\n")
    inferred = source.count("inferred")
    print(
        f"{args.output}: {len(lines)} contours, {inferred} inferred, neighbours agree {agree}/{checks}"
    )


if __name__ == "__main__":
    main()
