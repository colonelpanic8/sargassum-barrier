"""Check the load archive and build the offline component comparison."""

import json
import math
from pathlib import Path

from . import freeboard, limits
from .loads import read_csv
from .longrun import DESTINATION
from .three_view import RELEASES

TEMPLATE = Path(__file__).with_suffix(".html")
REPORT = Path("reports/limits.html")
METRICS = {
    "anchor": "Anchor resultant",
    "axial": "Both longitudinal ropes",
    "upper": "Upper bridle",
    "lower": "Lower bridle",
    "rope": "Mooring rope at lower eye",
    "anchor_horizontal": "Horizontal anchor pull",
    "anchor_uplift": "Anchor uplift",
    "post_down": "Downward pull at a post",
    "contact": "Buoy contact with a post",
}


def forces(row: dict) -> dict:
    loads = {}
    for key in METRICS:
        magnitude = float(row[key + "_N"])
        t = float(row[key + "_s"])
        if (
            not math.isfinite(magnitude)
            or magnitude < 0
            or not 0 <= t <= float(row.get("duration_s", row.get("end_s", 0)))
        ):
            raise ValueError(f"Invalid {key} peak or timestamp")
        if key == "axial":
            location = f"Segment {int(row['axial_segment_index']) + 1}"
        elif key == "post_down":
            location = f"Post {int(row['post_index']) + 1}"
        else:
            location = row[key + "_line"]
        loads[key] = [magnitude, location, t]
    h = float(row["horizontal_at_anchor_peak_N"])
    v = float(row["vertical_at_anchor_peak_N"])
    if not math.isclose(math.hypot(h, v), float(row["anchor_N"]), abs_tol=0.02):
        raise ValueError("Components must be simultaneous with the anchor peak")
    loads["anchor"].extend([h, v])
    return loads


def paths(config: dict, folder: Path) -> dict:
    series = {
        name: {"title": spec["title"], "vary": spec["vary"], "points": []}
        for name, spec in config["paths"].items()
    }
    rows = read_csv(folder / "evaluations.csv")
    if len({r["model"] for r in rows}) != 1:
        raise ValueError("Missing or mixed model revisions in the load archive")
    for row in rows:
        if not row["paths"]:
            continue
        if row["status"] != "ok":
            raise ValueError("Incomplete or outdated load archive. Run just limits.")
        for tag in row["paths"].split(";"):
            name, v = tag.split(":")[0].split("=")
            value = float(v)
            expected = limits.path_inputs(config["base"], config["paths"][name], value)
            if any(abs(float(row[key]) - expected[key]) > 0.00001 for key in limits.INPUTS):
                raise ValueError(f"Incorrect inputs on {name} at {value}")
            series[name]["points"].append(
                {
                    "x": value,
                    **{
                        k: float(row[k])
                        for k in (
                            *limits.INPUTS,
                            "duration_s",
                            "steepness",
                            "height_to_depth",
                            "ursell",
                            "breaking_height_m",
                            "max_surge_12hz_m",
                            "max_immersion_12hz",
                        )
                    },
                    "breaking": row["beyond_breaking"] == "True",
                    "loads": forces(row),
                }
            )
    for name, series_item in series.items():
        grid = config["paths"][name]["values"]
        pts = series_item["points"]
        pts.sort(key=lambda p: p["x"], reverse=grid[0] > grid[-1])
        sampled = {p["x"] for p in pts}
        if len(pts) != len(sampled) or not sampled.issuperset(grid):
            raise ValueError(f"Duplicate or missing observations on {name}")
    return series


def stability(config: dict, folder: Path, brackets: list[dict]) -> list[dict]:
    """Match every refinement to its original endpoint and the corresponding solver run."""
    specification = config["numerics_check"]
    requested = {(c["path"], c["reference"]) for c in specification["brackets"]}
    variants = {"default": {}, **specification["runs"]}
    endpoints = {
        (b["path"], b["reference"], side, variant): b
        for b in brackets
        if b["status"] == "bracketed" and (b["path"], b["reference"]) in requested
        for side in ("lower", "upper")
        for variant in variants
    }
    evaluations = {limits.key(r, r): r for r in read_csv(folder / "evaluations.csv")}
    rows = read_csv(folder / "numerics.csv")
    for row in rows:
        name, metric, side, variant = (row[k] for k in ("path", "reference", "endpoint", "variant"))
        bracket = endpoints.pop((name, metric, side, variant), None)
        if not bracket:
            raise ValueError(f"Unexpected numerical check on {name}")
        value, level = float(bracket[side]), float(bracket["level_N"])
        inputs = limits.path_inputs(config["base"], config["paths"][name], value)
        settings = {**limits.NUMERICS, **variants[variant]}
        run = evaluations.get(limits.key(inputs, settings))
        if (
            not run
            or row["status"] != "ok"
            or run["status"] != "ok"
            or float(row["value"]) != value
            or float(row["level_N"]) != level
            or any(float(row[k]) != v for k, v in settings.items())
            or float(row["peak_N"]) != float(run[bracket["metric"]])
            or row["reaches_level"] != str(float(row["peak_N"]) >= level)
        ):
            raise ValueError(f"Numerical check disagrees with archived run on {name}")
        row["delta_N"] = round(float(row["peak_N"]) - float(bracket[f"{side}_peak_N"]), 2)
        row["margin_N"] = round(float(row["peak_N"]) - level, 2)
        row["changed_side"] = (side == "upper") != (float(row["peak_N"]) >= level)
    if endpoints:
        raise ValueError(f"Missing numerical checks for {list(endpoints)}")
    return rows


def releases(folder: Path = RELEASES) -> list[dict]:
    """What-if replays in which an anchor lets go at the comparison load."""
    if not (folder / "summary.csv").is_file():
        return []
    events: dict[str, list] = {}
    for row in read_csv(folder / "releases.csv"):
        events.setdefault(row["scenario"], []).append(
            [row["line"], float(row["t_s"]), float(row["resultant_N"])]
        )
    return [
        {
            "name": row["scenario"],
            "title": row["title"],
            "directional": row["directional"] == "True",
            "breaking": row["beyond_breaking"] == "True",
            "start": float(row["record_start_s"]),
            "seconds": float(row["clip_s"]),
            "axial": float(row["peak_axial_N"]),
            "surge": float(row["final_surge_m"]),
            "events": events[row["scenario"]],
        }
        for row in read_csv(folder / "summary.csv")
    ]


def payload(folder: Path = limits.OUTPUT, records: Path = DESTINATION) -> dict:
    config = json.loads(limits.CONFIG.read_text())
    curves = paths(config, folder)
    levels = {}
    checks = read_csv(folder / "brackets.csv")
    scan = read_csv(folder / "levels.csv")
    expected_scan = {
        (name, key, float(level))
        for name in curves
        for key, spec in config["references"].items()
        for level in spec["scan_levels_N"]
    }
    observed = set()
    for row in checks + scan:
        name = row["path"]
        metric = row["metric"].removesuffix("_N")
        level = float(row["level_N"])
        if metric not in METRICS or level <= 0 or row["reference"] != metric:
            raise ValueError("Inconsistent reference levels")
        if "points" in row:
            if levels.setdefault(metric, level) != level or (name, metric) in observed:
                raise ValueError("Inconsistent or duplicate reference levels")
            observed.add((name, metric))
        else:
            entry = (name, metric, level)
            if entry not in expected_scan:
                raise ValueError(f"Unexpected comparison {entry}")
            expected_scan.remove(entry)
        points = [(p["x"], p["loads"][metric][0]) for p in curves[name]["points"]]
        test = limits.crossing(points, level)
        if (
            len(points) != int(row.get("points", len(points)))
            or test["status"] != row["status"]
            or test["max_ratio"] != float(row["max_ratio"])
            or any((float(row[k]) if row[k] else None) != test[k] for k in ("lower", "upper"))
        ):
            raise ValueError(f"Archived crossing disagrees with {name} for {metric}")
    if expected_scan:
        raise ValueError(f"Missing alternative comparisons {sorted(expected_scan)}")
    if len(checks) != len(curves) * len(levels) or set(levels) != {"anchor", "axial"}:
        raise ValueError("Expected anchor and combined axial comparisons on every path")
    runs = []
    for r in sorted(read_csv(records / "summary.csv"), key=lambda r: (r["state"], r["seed"])):
        name = r["state"] + "-" + r["seed"]
        full = read_csv(records / (name + ".components.csv"))[0]
        if full["state"] != r["state"] or full["seed"] != r["seed"] or full["end_s"] != "1800":
            raise ValueError(f"Wrong component history for {name}")
        runs.append({"name": name, "hs": float(r["spectral_hs_m"]), "loads": forces(full)})
    wet = []
    for a, b in freeboard.brackets(read_csv(freeboard.OUTPUT / "sweep.csv")):
        wet.append(
            {
                "name": a["path"],
                "clear": float(a["current_mps"]),
                "wet": float(b["current_mps"]),
                "first": float(a["min_freeboard_m"]),
                "last": float(b["min_freeboard_m"]),
                **{
                    k: float(b[k])
                    for k in (*limits.INPUTS, "rope_m", "anchor_N", "minimum_time_s", "minimum_x_m")
                },
            }
        )
    version = read_csv(folder / "evaluations.csv")[0]["model"]
    return {
        "metrics": METRICS,
        "levels": levels,
        "paths": curves,
        "runs": runs,
        "wet": wet,
        "model": version,
        "current": version == limits.model_hash(),
        "minimal": read_csv(folder / "minimal.csv"),
        "scan": scan,
        "checks": stability(config, folder, checks),
        "clips": [p.stem for p in sorted((REPORT.parent / "crossings").glob("*.html"))],
        "longclips": [p.stem for p in sorted((records.parent / "peaks").glob("*.json"))],
        "releases": releases(),
    }


def render(target: Path = REPORT):
    blob = json.dumps(payload(), separators=(",", ":"), allow_nan=False).replace("<", "\\u003c")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(TEMPLATE.read_text().replace("__SCREENING__", blob))
    return target


if __name__ == "__main__":
    print(render())
