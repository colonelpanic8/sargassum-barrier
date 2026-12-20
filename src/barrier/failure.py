"""Rerun each anchor-load crossing with anchors that let go at the comparison load."""

import argparse
import csv
import gzip
import json
import math
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from . import crossings, limits
from .history import ForceHistory
from .irregular import OUTPUT as SPECTRA
from .irregular import rebase, setup
from .loads import read_csv
from .longrun import DESTINATION as LONGRUN
from .longrun import DURATION, MULTIPLE, SUBSTEPS
from .mooring import IDS
from .simulate import FPS, case_config, simulate
from .three_view import PATH_NAMES, RELEASES

ARMED_S = 2.0
LEAD_S = 4
TAIL_S = 5
HOLD_S = 45
LIMIT_S = 60
UNITS = {"height_m": " m", "current_mps": " m/s", "scale": "×"}


def law(armed_s: float = ARMED_S) -> dict:
    reference = json.loads(limits.CONFIG.read_text())["references"]["anchor"]
    return {"anchor_N": reference["level_N"], "armed_s": armed_s}


def regular() -> dict[str, crossings.Pair]:
    return {f"release-{p.path}": p for p in crossings.pairs() if p.metric == "anchor"}


def seas() -> dict[str, tuple[str, int]]:
    """Half-hour records whose anchor resultant reached the release load."""
    level = law()["anchor_N"]
    return {
        f"release-{row['state']}-{row['seed']}": (row["state"], int(row["seed"]))
        for path in sorted(LONGRUN.glob("?-*.components.csv"))
        for row in read_csv(path)[:1]
        if float(row["anchor_N"]) >= level
    }


def _length(releases: list[dict], start_s: float, limit: int) -> int:
    """Follow the reach long enough to see whether the surviving legs catch it."""
    tail = TAIL_S if len(releases) == len(IDS) else HOLD_S
    return min(limit, math.ceil(releases[-1]["t_s"] - start_s + tail))


def _finish(data: dict, loads: ForceHistory, start: int, length: int) -> dict:
    """Keep the clip's own time base beside each release's time in the full record."""
    hz = loads.hz
    window = slice(start * hz // FPS, (start + length * FPS) * hz // FPS + 1)
    offset = start / FPS
    record = data["failure"]
    record["releases"] = [
        {**r, "record_s": r["t_s"], "t_s": round(r["t_s"] - offset, 6)} for r in record["releases"]
    ]
    record["peak_axial_N"] = round(float(loads.axial[window].max()), 1)
    record["peak_rope_N"] = round(float(loads.rope[window].max()), 1)
    record["final_surge_m"] = data["frames"][-1]["max_surge_m"]
    return data


def run_regular(slug: str) -> dict:
    pair = regular()[slug]
    cfg = case_config("case1")
    cfg.update(pair.above["inputs"])
    setting = pair.above["setting"]
    cfg.update(case=slug, title=f"{PATH_NAMES[pair.path]} · {setting:.8g}{UNITS[pair.vary]}")
    hz = FPS * int(limits.NUMERICS["substeps"])
    loads = ForceHistory(LIMIT_S, hz)
    with limits._quiet(), np.errstate(over="raise", invalid="raise"):
        data = simulate(
            cfg,
            duration=LIMIT_S,
            history=loads,
            failure=law(),
            substeps=int(limits.NUMERICS["substeps"]),
            warmup=int(limits.NUMERICS["warmup"]),
            max_line_step=limits.NUMERICS["max_line_step"],
        )
    releases = data["failure"]["releases"]
    if not releases:
        raise ValueError(f"{slug}: no anchor reached the release load")
    length = _length(releases, 0, LIMIT_S)
    data["frames"] = data["frames"][: length * FPS + 1]
    data["failure"].update(
        intact_peak_N=pair.above["expected"],
        wave_flags=limits.wave_flags(cfg["height_m"], cfg["period_s"], data["depth_m"]),
    )
    return _finish(data, loads, 0, length)


def first_sampled(state: str, seed: int, level: float) -> float:
    with np.load(LONGRUN / f"{state}-{seed}.npz", allow_pickle=False) as data:
        if tuple(data["line_ids"]) != IDS or int(data["fps"]) != FPS:
            raise ValueError("Long-run time base or line order differs")
        pull = np.hypot(data["anchor_horizontal_N"], data["anchor_vertical_N"]).max(axis=1)
    return float(np.argmax(pull >= level)) / FPS


def run_sea(slug: str) -> dict:
    state, seed = seas()[slug]
    info = next(r for r in read_csv(SPECTRA / "spectra.csv") if r["state"] == state)
    info = {**info, "midpoint_m": float(info["midpoint_m"]), "depth_m": float(info["depth_m"])}
    cfg, wave = setup(info, seed)
    cfg.update(case=slug, title=f"Sea {state.upper()} · {seed} · first release")
    full = DURATION * MULTIPLE
    rule = law(0.0)
    estimate = first_sampled(state, seed, rule["anchor_N"])
    for _ in range(2):
        start = max(0, math.floor(estimate - LEAD_S)) * FPS
        end = min(full, start // FPS + LIMIT_S)
        loads = ForceHistory(end, FPS * SUBSTEPS)
        with limits._quiet(), np.errstate(over="raise", invalid="raise"):
            data = simulate(
                cfg,
                duration=end,
                directional_wave=wave,
                history=loads,
                failure=rule,
                capture_frames=range(start, end * FPS + 1),
                substeps=SUBSTEPS,
            )
        releases = data["failure"]["releases"]
        if not releases:
            raise ValueError(f"{slug}: no anchor reached the release load")
        first = releases[0]["t_s"]
        if first >= min(start / FPS + 1, estimate):
            break
        # A peak between two archived 24 Hz samples can release an anchor in an earlier wave.
        estimate = first
    else:
        raise ValueError(f"{slug}: first release precedes the saved frames")
    length = _length(releases, start / FPS, end - start // FPS)
    clip = rebase(data, start, full, length)
    return _finish(clip, loads, start, length)


def build(slug: str) -> dict:
    data = run_regular(slug) if slug in regular() else run_sea(slug)
    RELEASES.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, allow_nan=False, separators=(",", ":")) + "\n"
    with (
        (RELEASES / f"{slug}.json.gz").open("wb") as target,
        gzip.GzipFile(fileobj=target, mode="wb", filename="", mtime=0) as stream,
    ):
        stream.write(text.encode())
    record = data["failure"]
    print(
        f"{slug}: "
        + ", ".join(f"{r['line']} at {r['t_s']:.2f} s" for r in record["releases"])
        + f" · {len(data['frames']) - 1} frames",
        flush=True,
    )
    cfg = data["assumptions"]
    return {
        "scenario": slug,
        "title": data["title"],
        **{k: cfg[k] for k in limits.INPUTS},
        "directional": "components" in data["wave"],
        "beyond_breaking": bool(record.get("wave_flags", {}).get("beyond_breaking", False)),
        "release_N": record["anchor_N"],
        "armed_s": record["armed_s"],
        "record_start_s": data.get("excerpt_start_s", 0.0),
        "clip_s": data["frames"][-1]["t_s"],
        "released": len(record["releases"]),
        "peak_axial_N": record["peak_axial_N"],
        "peak_rope_N": record["peak_rope_N"],
        "final_surge_m": record["final_surge_m"],
        "releases": record["releases"],
    }


def write_tables(rows: list[dict], directory: Path = RELEASES) -> None:
    rows = sorted(rows, key=lambda r: r["scenario"])
    events = [
        {"scenario": row["scenario"], "order": i, **release}
        for row in rows
        for i, release in enumerate(row["releases"], 1)
    ]
    for name, table in (
        ("summary.csv", [{k: v for k, v in r.items() if k != "releases"} for r in rows]),
        ("releases.csv", events),
    ):
        with (directory / name).open("w", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(table[0]), lineterminator="\n")
            writer.writeheader()
            writer.writerows(table)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jobs", type=int, default=1)
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("Use a positive worker count")
    slugs = [*regular(), *reversed(seas())]
    with ProcessPoolExecutor(max_workers=args.jobs) as pool:
        rows = list(pool.map(build, slugs))
    for stale in set(RELEASES.glob("release-*.json.gz")) - {
        RELEASES / f"{s}.json.gz" for s in slugs
    }:
        stale.unlink()
    write_tables(rows)


if __name__ == "__main__":
    main()
