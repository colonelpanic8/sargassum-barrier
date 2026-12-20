"""Illustrative, transverse-only floating screen coupled to MoorDyn-C."""

import argparse
import csv
import json
import math
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.optimize import brentq

from . import heave
from .bed import Bed
from .bridle import Bridles
from .history import ForceHistory
from .mooring import IDS, Moorings
from .scene import SPEC
from .spectrum import kinematics
from .survey import MAIN, read_marks, reference_lines

CONFIG = Path("data/illustrative-reach.json")
DESTINATION = Path("data/derived/sim")
FPS = 24
INTERVALS = 100
DURATION = 10


def reach(spacing: float) -> dict:
    line = reference_lines(read_marks())[MAIN]
    bed = Bed()
    start = line.length / 2 - 2 * spacing
    points = [line.interpolate(start + i * spacing) for i in range(5)]
    depths = [bed.depth(p.x, p.y) for p in points]
    if None in depths:
        raise ValueError("Missing water depths on the selected reach")
    dx = points[-1].x - points[0].x
    dy = points[-1].y - points[0].y
    bearing = math.degrees(math.atan2(dx, dy))
    return {
        "origin_utm16n_m": [round(points[0].x, 3), round(points[0].y, 3)],
        "start_chainage_m": round(start, 3),
        "grid_bearing_deg": round(bearing, 5),
        "seaward_grid_bearing_deg": round((bearing + 90) % 360, 5),
        "axes": "Local X along the south-to-north chord, Y shoreward, Z upward in metres",
        "sampled_depths_m": depths,
        "depth_m": float(np.median([v for v in depths if v is not None])),
    }


def case_config(name: str) -> dict:
    cfg = json.loads(CONFIG.read_text())
    data = json.loads(SPEC.read_text())
    user = data["user_entered_case"]
    sketch = data["illustrative_geometry"]
    if any(
        user[key] != 0
        for key in (
            "direction_deg_to_barrier_normal",
            "wind_direction_deg",
            "current_direction_deg",
        )
    ):
        raise ValueError("The transverse test only supports forcing normal to the boom")
    cfg.update(
        case=name,
        height_m=user["hs_m"],
        period_s=user["tp_s"],
        current_mps=user["current_speed_mps"],
        wind_mps=user["wind_speed_mps"],
        blocked_fraction=user["sargassum_loaded_depth_m"] / sketch["draft_m"],
        draft_m=sketch["draft_m"],
        freeboard_m=sketch["freeboard_m"],
    )
    cfg.update(cfg.pop("cases")[name])
    if cfg["height_m"] < 0 or cfg["period_s"] <= 0 or not 0 <= cfg["blocked_fraction"] <= 1:
        raise ValueError("Invalid wave parameters or blockage fraction")
    return cfg


def wave_parameters(height: float, period: float, depth: float, gravity: float) -> dict:
    """Use a single regular wave of the entered height. Solve finite-depth dispersion."""
    omega = math.tau / period
    k = brentq(
        lambda v: gravity * v * math.tanh(v * depth) - omega**2, 0, max(10, 2 * omega**2 / gravity)
    )
    return {"amplitude_m": height / 2, "k_rad_m": k, "omega_rad_s": omega}


def internal_forces(
    y: np.ndarray, z: np.ndarray, v: np.ndarray, vz: np.ndarray, dx: float, net: dict
) -> tuple[np.ndarray, np.ndarray]:
    """Elastic, tension-only chords with axial dashpots and free transverse ends."""
    dy, dz = np.diff(y), np.diff(z)
    length = np.sqrt(dx**2 + dy**2 + dz**2)
    rate = (dy * np.diff(v) + dz * np.diff(vz)) / length
    tension = np.maximum(
        0.0, (net["combined_ea_N"] * (length - dx) + net["damping_Ns"] * rate) / dx
    )
    shear = tension * dy / length
    force = np.zeros_like(y)
    force[:-1] += shear
    force[1:] -= shear
    return force, tension


def screen_drag(
    relative: np.ndarray, width: np.ndarray, area_cd_per_m: float | np.ndarray, density: float
) -> np.ndarray:
    return 0.5 * density * area_cd_per_m * width * relative * np.abs(relative)


def simulate(
    cfg: dict,
    *,
    warmup: int = 80,
    substeps: int = 10,
    duration: int = DURATION,
    max_line_step: float = 0.00026,
    intervals: int = INTERVALS,
    directional_wave: dict | None = None,
    top_trace: np.ndarray | None = None,
    history: ForceHistory | None = None,
    freeboard_trace: np.ndarray | None = None,
    save_frames: bool = True,
    capture_frames: range | None = None,
    failure: dict | None = None,
) -> dict:
    if (
        warmup < 0
        or substeps < 1
        or duration <= 0
        or max_line_step <= 0
        or intervals < 4
        or intervals % 4
    ):
        raise ValueError("Invalid simulation interval")
    if failure is not None and not (
        math.isfinite(failure["anchor_N"]) and failure["anchor_N"] > 0 and failure["armed_s"] >= 0
    ):
        raise ValueError("Invalid anchor release load or arming time")
    hz = FPS * substeps
    if top_trace is not None and (
        top_trace.shape != (duration * hz + 1, 6) or top_trace.dtype != np.float64
    ):
        raise ValueError("Expected a float64 row for each integration step and six moorings")
    if history is not None and (history.hz != hz or len(history.rope) != duration * hz + 1):
        raise ValueError("Force history time base differs from the simulation")
    dt = 1 / hz
    line_steps = math.ceil(dt / max_line_step)
    max_line_step = dt / line_steps
    geometry = reach(cfg["spacing_m"])
    depth = geometry["depth_m"]
    wave = wave_parameters(cfg["height_m"], cfg["period_s"], depth, cfg["g_m_s2"])
    amplitude, k, omega = wave["amplitude_m"], wave["k_rad_m"], wave["omega_rad_s"]
    draft = cfg["draft_m"]
    orbital = amplitude * omega * math.cosh(k * (depth - draft / 2)) / math.sinh(k * depth)
    x = np.linspace(0.0, cfg["spacing_m"] * 4, intervals + 1)
    if directional_wave is not None:
        directional_wave = {**directional_wave, "origin_x_m": float(x[-1] / 2)}
    step = intervals // 4
    rig = Bridles(cfg, step)
    wave_x = np.r_[x, rig.eye[:, 0]]
    field = (
        kinematics(directional_wave, wave_x, depth, draft) if directional_wave is not None else None
    )
    dx = float(x[1])
    width = np.full_like(x, dx)
    width[[0, -1]] = dx / 2
    net = cfg["net"]
    inertia = width * net["inertia_kg_m"]
    fraction = cfg["blocked_fraction"]
    wet_area_cd = draft * ((1 - fraction) * net["clean_cd"] + fraction * net["blocked_cd"])
    dry_area_cd = cfg["freeboard_m"] * net["air_cd"]
    y, v, z, vz = (np.zeros_like(x) for _ in range(4))
    free_heave = "heave" in cfg
    if free_heave:
        heave.validate(cfg)
    if freeboard_trace is not None and (
        not free_heave
        or freeboard_trace.shape != (duration * hz + 1, len(x))
        or freeboard_trace.dtype != np.float64
    ):
        raise ValueError("Freeboard trace needs free heave and one float64 row per time step")
    incident = np.zeros_like(x)
    incident_v = np.zeros_like(x)
    mooring_loads = np.zeros_like(rig.eye)
    buoy_surface = np.zeros(len(rig.eye))
    buoy_vertical = np.zeros_like(buoy_surface)
    speed = np.zeros_like(wave_x)
    frames = []
    releases = []
    ramp_time = max(1, min(20, warmup))
    with (
        TemporaryDirectory(prefix="barrier-") as directory,
        closing(Moorings(Path(directory), cfg, depth, max_line_step)) as moorings,
    ):
        for n in range(-warmup * hz, duration * hz + 1):
            time = n / hz
            elapsed = time + warmup
            ramp = 0.5 - 0.5 * math.cos(math.pi * min(1.0, elapsed / ramp_time))
            reactions = rig.react(y, z, v, vz)
            water_u = ramp * (cfg["current_mps"] + speed[: len(x)])
            if free_heave:
                wet_area_cd, dry_area_cd = heave.area_coefficients(incident - z, cfg)
            drag = screen_drag(water_u - v, width, wet_area_cd, cfg["seawater_kg_m3"])
            drag += screen_drag(ramp * cfg["wind_mps"] - v, width, dry_area_cd, cfg["air_kg_m3"])
            coupling, axial = internal_forces(y, z, v, vz, dx, net)
            if n >= 0 and freeboard_trace is not None:
                freeboard_trace[n] = z + cfg["freeboard_m"] - incident
            if n >= 0 and history is not None:
                history.record(n, moorings, rig, axial, reactions)
            if n >= 0 and top_trace is not None:
                top_trace[n] = moorings.top_tensions()
            if (
                save_frames
                and n >= 0
                and n % substeps == 0
                and (capture_frames is None or n // substeps in capture_frames)
            ):
                boom = np.column_stack((x, y, z)).round(3)
                lines = moorings.snapshot()
                rig.annotate(lines, boom, buoy_surface)
                frames.append(
                    {
                        "t_s": round(time, 6),
                        "boom": boom.tolist(),
                        "lines": lines,
                        "screen_force_N": round(float(drag.sum()), 1),
                        "max_net_axial_N": round(float(axial.max()), 1),
                        "top_reaction_y_N": round(float(reactions[:, 1].sum()), 1),
                        "top_reaction_z_N": reactions[:, 2].round(1).tolist(),
                        "max_surge_m": round(float(np.abs(y).max()), 3),
                    }
                )
                if free_heave:
                    freeboard = z + cfg["freeboard_m"] - incident
                    frames[-1].update(
                        incident_z_m=incident.round(4).tolist(),
                        min_freeboard_m=round(float(freeboard.min()), 5),
                        submerged_length_m=round(float(heave.submerged_length(freeboard, dx)), 4),
                    )
            if n == duration * hz:
                break
            if failure is not None and time >= failure["armed_s"]:
                for leg, (pull, lift) in enumerate(moorings.anchor_components()):
                    if leg not in moorings.sites and math.hypot(pull, lift) >= failure["anchor_N"]:
                        moorings.release(leg)
                        releases.append(
                            {
                                "line": IDS[leg],
                                "t_s": round(time, 6),
                                "resultant_N": round(math.hypot(pull, lift), 1),
                                "horizontal_N": round(pull, 1),
                                "vertical_N": round(lift, 1),
                            }
                        )
            if free_heave:
                lift = width * heave.support(incident - z, incident_v - vz, cfg)
                lift += heave.vertical_coupling(axial, dx, y, z)
                lift[::step] += reactions[:, 2]
                vz += dt * lift / (width * cfg["heave"]["inertia_kg_m"])
                z += dt * vz
                if not np.isfinite(z).all() or z.min() - draft < -depth or np.max(np.abs(vz)) > 50:
                    raise ArithmeticError(
                        f"Vertical response exceeded model domain at t = {time} s"
                    )
            force = drag + coupling
            force[::step] += reactions[:, 1]
            v += dt * force / inertia
            y += dt * v
            ramp_next = 0.5 - 0.5 * math.cos(math.pi * min(1.0, (elapsed + dt) / ramp_time))
            next_eye = rig.advance(
                mooring_loads,
                buoy_surface,
                ramp * (cfg["current_mps"] + speed[len(x) :]),
                buoy_vertical,
                dt,
            )
            locations = np.concatenate((y, next_eye[:, 1]))
            if field is None:
                phase = np.cos(k * locations - omega * (time + dt))
                elevation, speed = amplitude * phase, orbital * phase
            else:
                elevation, speed = field(locations, time + dt)
            surface = ramp_next * elevation
            next_z, next_buoy_surface = surface[: len(x)], surface[len(x) :]
            if free_heave:
                incident_v = (next_z - incident) / dt
                incident = next_z
            else:
                vz = (next_z - z) / dt
                z = next_z
            buoy_vertical = (next_buoy_surface - buoy_surface) / dt
            buoy_surface = next_buoy_surface
            if (
                not np.isfinite(next_eye).all()
                or np.max(np.abs(v)) > 50
                or np.max(np.abs(rig.velocity)) > 50
            ):
                raise ArithmeticError(f"Integration unstable at t = {time} s")
            mooring_loads = moorings.step(rig.eye, rig.velocity, elapsed, dt)
            rig.eye = next_eye
    result = {
        "case": cfg["case"],
        "title": cfg["title"],
        "fps": FPS,
        "depth_m": depth,
        "wave": wave if directional_wave is None else directional_wave,
        "current_mps": cfg["current_mps"],
        "wind_mps": cfg["wind_mps"],
        "blocked_fraction": fraction,
        "reach": geometry,
        "assumptions": cfg,
        "numerics": {
            "warmup_s": warmup,
            "ramp_s": ramp_time,
            "screen_intervals": intervals,
            "screen_dt_s": dt,
            "max_moordyn_dt_s": max_line_step,
        },
        "frames": frames,
    }
    if failure is not None:
        result["failure"] = {**failure, "releases": releases}
    return result


def summary(result: dict) -> dict:
    frames = result["frames"]
    top = max((line["tension_N"], line["id"], f["t_s"]) for f in frames for line in f["lines"])
    return {
        "case": result["case"],
        "sampled_peak_top_N": top[0],
        "line": top[1],
        "time_s": top[2],
        "sampled_peak_anchor_N": max(line["anchor_N"] for f in frames for line in f["lines"]),
        "sampled_peak_net_axial_N": max(f["max_net_axial_N"] for f in frames),
        "sampled_peak_upper_N": max(line["bridle_upper_N"] for f in frames for line in f["lines"]),
        "sampled_peak_lower_N": max(line["bridle_lower_N"] for f in frames for line in f["lines"]),
        "sampled_peak_contact_N": max(line["contact_N"] for f in frames for line in f["lines"]),
        "max_surge_m": max(f["max_surge_m"] for f in frames),
    }


def run(
    name: str,
    destination: Path,
    *,
    warmup: int = 80,
    substeps: int = 10,
    max_line_step: float = 0.00026,
):
    result = simulate(
        case_config(name), warmup=warmup, substeps=substeps, max_line_step=max_line_step
    )
    destination.mkdir(parents=True, exist_ok=True)
    target = destination / f"{name}.json"
    target.write_text(json.dumps(result, separators=(",", ":"), allow_nan=False) + "\n")
    print(summary(result), flush=True)
    return summary(result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=list(json.loads(CONFIG.read_text())["cases"]))
    parser.add_argument("--out", type=Path, default=DESTINATION)
    parser.add_argument("--warmup", type=int, default=80)
    parser.add_argument("--substeps", type=int, default=10)
    parser.add_argument("--line-dt", type=float, default=0.00026)
    args = parser.parse_args()
    cases = [args.case] if args.case else list(json.loads(CONFIG.read_text())["cases"])
    rows = [
        run(name, args.out, warmup=args.warmup, substeps=args.substeps, max_line_step=args.line_dt)
        for name in cases
    ]
    if not args.case:
        with (args.out / "summary.csv").open("w", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)


if __name__ == "__main__":
    main()
