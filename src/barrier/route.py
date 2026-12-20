"""Assumed moorings along the whole mapped barrier, with every post moving along one shoreward axis."""

import argparse
import csv
import json
import math
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

import moordyn
import numpy as np

from .bed import Bed
from .bridle import Bridles, immersed_fraction
from .mooring import Moorings
from .simulate import DURATION, FPS, case_config, reach, screen_drag, wave_parameters
from .site_view import Frame, sounded
from .survey import MAIN, read_marks, reference_lines

CONFIG = Path("data/illustrative-route.json")
DESTINATION = Path("data/derived/route")
# MoorDyn has one flat bed. Each leg is lowered so that its own anchor depth meets it.
BED_MARGIN_M = 2.0
SECTION_M = 100


def course(cfg: dict) -> dict:
    """Evenly spaced nodes on the mapped main route, in the pilot reach's local axes."""
    plan = json.loads(CONFIG.read_text())
    line = reference_lines(read_marks())[MAIN]
    frame = reach(cfg["spacing_m"])
    spacing = plan["node_spacing_m"]
    half = int(line.length / 2 // spacing)
    chainage = line.length / 2 + spacing * np.arange(-half, half + 1)
    utm = np.array([line.interpolate(c).coords[0] for c in chainage])
    bearing = math.radians(frame["grid_bearing_deg"])
    axes = np.array(
        [[math.sin(bearing), math.cos(bearing)], [-math.cos(bearing), math.sin(bearing)]]
    )
    rest = (utm - frame["origin_utm16n_m"]) @ axes.T
    tangent = np.gradient(rest, axis=0)
    tangent /= np.linalg.norm(tangent, axis=1)[:, None]
    normal = np.column_stack((-tangent[:, 1], tangent[:, 0]))
    bed = Bed()
    depth = np.array([survey_depth(bed, x, y) or bed.depth(x, y) or math.nan for x, y in utm])
    sounding = sounded_depth(frame, utm)
    depth = np.where(np.isfinite(sounding), sounding, depth)
    if not np.isfinite(depth).all():
        raise ValueError("Missing water depths on the mapped route")
    return {
        "plan": plan,
        "frame": frame,
        "axes": axes,
        "chainage": chainage,
        "utm": utm,
        "rest": rest,
        "normal": normal,
        "depth": depth,
        "bed": bed,
    }


def sounded_depth(frame: dict, utm: np.ndarray) -> np.ndarray:
    """Depths between the 2025 echo-sounded contours, NaN beyond them."""
    local = Frame(tuple(frame["origin_utm16n_m"]), frame["grid_bearing_deg"])
    return np.round(-sounded(local, *local.local(utm[:, 0], utm[:, 1])), 3)


def survey_depth(bed: Bed, east: float, north: float) -> float | None:
    """Interpolate between pixel centres. A gap in any of the four leaves the depth unknown."""
    a = bed.transform
    col, row = (east - a.c) / a.a - 0.5, (north - a.f) / a.e - 0.5
    c, r = math.floor(col), math.floor(row)
    rows, cols = bed.z.shape
    if not (0 <= c < cols - 1 and 0 <= r < rows - 1):
        return None
    u, v = col - c, row - r
    block = bed.z[r : r + 2, c : c + 2]
    value = (1 - v) * ((1 - u) * block[0, 0] + u * block[0, 1]) + v * (
        (1 - u) * block[1, 0] + u * block[1, 1]
    )
    return round(-float(value), 3) if math.isfinite(value) else None


def layout(cfg: dict, path: dict) -> list[dict]:
    """Place the pilot's leg pattern along the route unless the plan lists the legs itself."""
    plan, chainage = path["plan"], path["chainage"]
    spacing = plan["node_spacing_m"]
    middle = len(chainage) // 2
    rows = plan.get("moorings")
    if not rows:
        rows = []
        for side, key in (("offshore", "offshore_spacing_m"), ("inshore", "inshore_spacing_m")):
            step = round(plan[key] / spacing)
            reach_nodes = (middle - round(plan["end_margin_m"] / spacing)) // step
            for j in range(-reach_nodes, reach_nodes + 1):
                rows.append({"side": side, "chainage_m": float(chainage[middle + j * step])})
    legs: list[dict] = []
    for row in rows:
        node = round((row["chainage_m"] - chainage[0]) / spacing)
        if not 0 <= node < len(chainage) or row["side"] not in ("offshore", "inshore"):
            raise ValueError(f"Mooring outside the route or with an unknown side: {row}")
        sign = 1.0 if row["side"] == "inshore" else -1.0
        offset = row.get("offset_m", cfg["horizontal_offset_m"])
        anchor = path["rest"][node] + sign * offset * path["normal"][node]
        east, north = path["frame"]["origin_utm16n_m"] + anchor @ path["axes"]
        raster = survey_depth(path["bed"], east, north)
        legs.append(
            {
                "id": row.get("id"),
                "node": node,
                "side": row["side"],
                "sign": sign,
                "chainage_m": round(float(chainage[node]), 3),
                "offset_m": offset,
                "rope_m": row.get("rope_m", cfg["rope_m"]),
                "chain_m": row.get("chain_m", cfg["chain_m"]),
                "anchor": anchor,
                "anchor_utm16n_m": [round(float(east), 3), round(float(north), 3)],
                "depth_m": raster if raster is not None else float(path["depth"][node]),
                "depth_source": "satellite at anchor" if raster is not None else "depth at post",
            }
        )
    sounding = sounded_depth(path["frame"], np.array([leg["anchor_utm16n_m"] for leg in legs]))
    for leg, depth in zip(legs, sounding, strict=True):
        if math.isfinite(depth):
            leg.update(depth_m=float(depth), depth_source="2025 echo sounding at anchor")
    legs.sort(key=lambda leg: (leg["side"] != "offshore", leg["node"]))
    counts = {"offshore": 0, "inshore": 0}
    for leg in legs:
        counts[leg["side"]] += 1
        leg["id"] = leg["id"] or f"{leg['side'][0].upper()}{counts[leg['side']]:02d}"
    if len({leg["id"] for leg in legs}) != len(legs):
        raise ValueError("Mooring IDs must be unique")
    return legs


def lower_eye(cfg: dict) -> tuple[float, float]:
    """Offset from the post and height of the lower eye with both ties at natural length."""
    rig = cfg["bridle"]
    rise = (
        cfg["freeboard_m"] + cfg["draft_m"] - rig["eye_above_center_m"] - rig["eye_below_center_m"]
    ) / 2
    return math.sqrt(rig["length_m"] ** 2 - rise**2), rise - cfg["draft_m"]


def deck(cfg: dict, path: dict, legs: list[dict], floor: float, max_step: float) -> str:
    rope, chain = cfg["rope"], cfg["chain"]
    reach_m, height = lower_eye(cfg)
    rows = [
        "--------------------------- MoorDyn v2 -----------------------------------",
        "Akumal mapped route. Assumed leg positions and generic properties.",
        "--------------------------- LINE TYPES -----------------------------------",
        "TypeName   Diam    Mass/m   EA     BA/-zeta   EI    Cd    Ca   CdAx   CaAx",
        "(name)     (m)     (kg/m)   (N)    (N-s/-)    (-)   (-)   (-)  (-)    (-)",
    ]
    for name, line in [("chain", chain), ("rope", rope)]:
        rows.append(
            f"{name} {line['diameter_m']} {line['mass_kg_m']} {line['ea_N']} "
            f"-{line['damping_ratio']} 0 1.2 1 0.1 0"
        )
    rows.extend(
        [
            "--------------------------- POINTS ---------------------------------------",
            "ID Type X Y Z Mass Volume CdA Ca",
            "(-) (-) (m) (m) (m) (kg) (m^3) (m^2) (-)",
        ]
    )
    count = len(legs)
    for i, leg in enumerate(legs, 1):
        x, y = leg["anchor"]
        rows.append(f"{i} Fixed {x:.4f} {y:.4f} {-floor} 0 0 0 0")
    for i, leg in enumerate(legs, 1):
        post, normal = path["rest"][leg["node"]], path["normal"][leg["node"]]
        x, y = post + leg["sign"] * (leg["offset_m"] - 0.99 * leg["chain_m"]) * normal
        rows.append(f"{count + i} Free {x:.4f} {y:.4f} {-floor} {cfg['junction_mass_kg']} 0 0.01 0")
    for i, leg in enumerate(legs, 1):
        x, y = path["rest"][leg["node"]] + [0, leg["sign"] * reach_m]
        z = height - (floor - leg["depth_m"])
        rows.append(f"{2 * count + i} Coupled {x:.4f} {y:.4f} {z:.4f} 0 0 0 0")
    rows.extend(
        [
            "--------------------------- LINES ----------------------------------------",
            "ID LineType AttachA AttachB UnstrLen NumSegs LineOutputs",
            "(-) (-) (-) (-) (m) (-) (-)",
        ]
    )
    for i, leg in enumerate(legs, 1):
        rows.append(f"{2 * i - 1} chain {i} {count + i} {leg['chain_m']} {chain['elements']} -")
        rows.append(
            f"{2 * i} rope {count + i} {2 * count + i} {leg['rope_m']} {rope['elements']} -"
        )
    rows.extend(
        [
            "--------------------------- OPTIONS --------------------------------------",
            "0 writeLog",
            f"{max_step:.17g} dtM",
            f"{floor} WtrDpth",
            f"{cfg['seawater_kg_m3']} WtrDnsty",
            f"{cfg['g_m_s2']} g",
            "500000 kBot",
            "30000 cBot",
            "0.5 dtIC",
            "10 TmaxIC",
            "0.01 threshIC",
            "1 disableOutTime",
            "---------------------------- END -----------------------------------------",
        ]
    )
    return "\n".join(rows) + "\n"


class Legs(Moorings):
    """Any number of two-part legs, each on a flat bed at its own anchor depth."""

    def __init__(self, directory: Path, text: str, legs: list[dict], floor: float, eyes):
        self.ids = [leg["id"] for leg in legs]
        self.drop = np.array([floor - leg["depth_m"] for leg in legs])
        source = directory / "lines.txt"
        source.write_text(text)
        self.system = moordyn.Create(str(source))
        if not self.system:
            raise RuntimeError("MoorDyn could not load the moorings")
        try:
            moordyn.SetLogLevel(self.system, 1)
            x = self.lowered(eyes).ravel().tolist()
            if moordyn.NCoupledDOF(self.system) != len(x):
                raise ValueError("Expected one coupled buoy eye for each leg")
            if moordyn.Init(self.system, x, [0.0] * len(x)) != 0:
                raise RuntimeError("MoorDyn initialisation failed")
            self.lines = [
                (moordyn.GetLine(self.system, 2 * i + 1), moordyn.GetLine(self.system, 2 * i + 2))
                for i in range(len(legs))
            ]
        except BaseException:
            self.close()
            raise

    def lowered(self, positions: np.ndarray) -> np.ndarray:
        return positions - np.column_stack((np.zeros((len(self.drop), 2)), self.drop))

    def step(
        self, positions: np.ndarray, velocities: np.ndarray, time: float, step: float
    ) -> np.ndarray:
        values = moordyn.Step(
            self.system,
            self.lowered(positions).ravel().tolist(),
            velocities.ravel().tolist(),
            time,
            step,
        )
        return np.asarray(values).reshape((len(self.ids), 3))

    def snapshot(self) -> list[dict]:
        output = []
        for name, drop, (chain, rope) in zip(self.ids, self.drop, self.lines, strict=True):
            end = moordyn.GetLineN(chain)
            coords = [moordyn.GetLineNodePos(chain, i) for i in range(end + 1)]
            coords.extend(
                moordyn.GetLineNodePos(rope, i) for i in range(1, moordyn.GetLineN(rope) + 1)
            )
            at_anchor = moordyn.GetLineNodeTen(chain, 0)
            at_top = moordyn.GetLineNodeTen(rope, moordyn.GetLineN(rope))
            output.append(
                {
                    "id": name,
                    "chain_end": end,
                    "nodes": np.round(np.asarray(coords) + [0, 0, drop], 3).tolist(),
                    "tension_N": round(math.hypot(*at_top), 1),
                    "anchor_N": round(math.hypot(*at_anchor), 1),
                    "anchor_horizontal_N": round(math.hypot(*at_anchor[:2]), 1),
                    "anchor_vertical_N": round(at_anchor[2], 1),
                    "top_vertical_N": round(-at_top[2], 1),
                }
            )
        return output


class Buoys(Bridles):
    """The pilot's buoy and tie model for any set of legs, left out of the pilot's own source."""

    def __init__(self, cfg: dict, station: np.ndarray, side: np.ndarray, reach: float, z: float):
        self.cfg = cfg["bridle"]
        self.rho = cfg["seawater_kg_m3"]
        self.g = cfg["g_m_s2"]
        self.side = side
        self.station = station
        self.eye = np.column_stack((np.zeros(len(side)), side * reach, np.full(len(side), z)))
        self.velocity = np.zeros_like(self.eye)
        self.attached_z = np.array([cfg["freeboard_m"], -cfg["draft_m"]])
        self.span = self.cfg["eye_above_center_m"] + self.cfg["eye_below_center_m"]
        self.post_relative_to_eye = self.attached_z - np.array([self.span, 0.0])
        self.tension = np.zeros((len(side), 2))
        self.force = np.zeros_like(self.eye)
        self.contact = np.zeros(len(side))

    def pull(self, y: np.ndarray, z: np.ndarray, v: np.ndarray, vz: np.ndarray) -> np.ndarray:
        """Return the force each buoy applies to its post through the two ties and any contact."""
        c = self.cfg
        dy = self.eye[:, 1] - y[self.station]
        dz = self.eye[:, 2, None] - z[self.station, None] - self.post_relative_to_eye
        dv = self.velocity[:, 1] - v[self.station]
        dvz = self.velocity[:, 2] - vz[self.station]
        length = np.hypot(dy[:, None], dz)
        rate = ((dy * dv)[:, None] + dz * dvz[:, None]) / length
        stretch = length - c["length_m"]
        self.tension = np.where(
            stretch > 0,
            np.maximum(0.0, c["ea_N"] * stretch / c["length_m"] + c["damping_Ns_m"] * rate),
            0.0,
        )
        per_m = self.tension / length
        penetration = c["post_clearance_m"] - self.side * dy
        self.contact = np.where(
            penetration > 0,
            np.maximum(
                0.0,
                c["contact_stiffness_N_m"] * penetration
                - c["contact_damping_Ns_m"] * self.side * dv,
            ),
            0.0,
        )
        self.force[:, 1] = dy * per_m.sum(axis=1) - self.side * self.contact
        self.force[:, 2] = (dz * per_m).sum(axis=1)
        return self.force


def chords(
    place: np.ndarray, speed: np.ndarray, rest: np.ndarray, net: dict
) -> tuple[np.ndarray, np.ndarray]:
    """Elastic, tension-only chords with axial dashpots between 3D post positions."""
    span = np.diff(place, axis=0)
    length = np.linalg.norm(span, axis=1)
    rate = (span * np.diff(speed, axis=0)).sum(axis=1) / length
    tension = np.maximum(
        0.0, (net["combined_ea_N"] * (length - rest) + net["damping_Ns"] * rate) / rest
    )
    pull = (tension / length)[:, None] * span
    force = np.zeros_like(place)
    force[:-1] += pull
    force[1:] -= pull
    return force, tension


def simulate(
    cfg: dict,
    *,
    warmup: int = 80,
    substeps: int = 10,
    duration: int = DURATION,
    max_line_step: float = 0.00026,
) -> dict:
    """Advance every post along the pilot's shoreward axis. Posts do not slide along the route.

    A common direction keeps the kinks of the mapped line from stretching the net as it surges.
    """
    if "heave" in cfg:
        raise ValueError("The route model prescribes post heights at the passing surface")
    hz = FPS * substeps
    dt = 1 / hz
    line_steps = math.ceil(dt / max_line_step)
    max_line_step = dt / line_steps
    path = course(cfg)
    legs = layout(cfg, path)
    rest, normal, depth = path["rest"], path["normal"], path["depth"]
    count = len(rest)
    station = np.array([leg["node"] for leg in legs])
    sign = np.array([leg["sign"] for leg in legs])
    leg_depth = np.array([leg["depth_m"] for leg in legs])
    median = float(np.median(depth))
    wave = wave_parameters(cfg["height_m"], cfg["period_s"], median, cfg["g_m_s2"])
    k, omega = wave["k_rad_m"], wave["omega_rad_s"]
    draft = cfg["draft_m"]

    def kinematics(local_depth: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        amplitude = np.minimum(wave["amplitude_m"], 0.39 * local_depth)
        orbital = (
            amplitude * omega * np.cosh(k * (local_depth - draft / 2)) / np.sinh(k * local_depth)
        )
        return amplitude, orbital

    amplitude, orbital = (np.concatenate(v) for v in zip(kinematics(depth), kinematics(leg_depth)))
    # Current, wind and waves all travel along the shoreward axis. Cross-flow on an oblique screen.
    cross = normal[:, 1]
    chord_rest = np.linalg.norm(np.diff(rest, axis=0), axis=1)
    width = np.zeros(count)
    width[:-1] += chord_rest / 2
    width[1:] += chord_rest / 2
    net = cfg["net"]
    inertia = width * net["inertia_kg_m"]
    fraction = cfg["blocked_fraction"]
    wet_area_cd = draft * ((1 - fraction) * net["clean_cd"] + fraction * net["blocked_cd"])
    dry_area_cd = cfg["freeboard_m"] * net["air_cd"]
    reach_m, height = lower_eye(cfg)
    rig = Buoys(cfg, station, sign, reach_m, height)

    def eyes(local: np.ndarray) -> np.ndarray:
        return np.column_stack((rest[station, 0], rest[station, 1] + local[:, 1], local[:, 2]))

    floor = float(max(depth.max(), leg_depth.max()) + BED_MARGIN_M)
    q, v, z, vz = (np.zeros(count) for _ in range(4))
    mooring_loads = np.zeros((len(legs), 3))
    buoy_surface = np.zeros(len(legs))
    buoy_vertical = np.zeros(len(legs))
    speed = np.zeros(count + len(legs))
    frames = []
    peak = {
        key: np.zeros(len(legs))
        for key in ("tension_N", "anchor_N", "bridle_upper_N", "bridle_lower_N")
    }
    peak_axial = 0.0
    ramp_time = max(1, min(20, warmup))
    with (
        TemporaryDirectory(prefix="barrier-") as directory,
        closing(
            Legs(
                Path(directory),
                deck(cfg, path, legs, floor, max_line_step),
                legs,
                floor,
                eyes(rig.eye),
            )
        ) as moorings,
    ):
        for n in range(-warmup * hz, duration * hz + 1):
            time = n / hz
            elapsed = time + warmup
            ramp = 0.5 - 0.5 * math.cos(math.pi * min(1.0, elapsed / ramp_time))
            reactions = rig.pull(q, z, v, vz)
            water = ramp * (cfg["current_mps"] + speed[:count])
            drag = screen_drag((water - v) * cross, width, wet_area_cd, cfg["seawater_kg_m3"])
            drag += screen_drag(
                (ramp * cfg["wind_mps"] - v) * cross, width, dry_area_cd, cfg["air_kg_m3"]
            )
            drag *= cross
            place = np.column_stack((rest[:, 0], rest[:, 1] + q, z))
            coupling, axial = chords(
                place, np.column_stack((np.zeros(count), v, vz)), chord_rest, net
            )
            if n >= 0:
                peak_axial = max(peak_axial, float(axial.max()))
                peak["tension_N"] = np.maximum(peak["tension_N"], moorings.top_tensions())
                peak["anchor_N"] = np.maximum(
                    peak["anchor_N"], [math.hypot(h, u) for h, u in moorings.anchor_components()]
                )
                for j, key in enumerate(("bridle_upper_N", "bridle_lower_N")):
                    peak[key] = np.maximum(peak[key], rig.tension[:, j])
            if n >= 0 and n % substeps == 0:
                boom = place.round(3)
                lines = moorings.snapshot()
                annotate(rig, cfg, lines, boom, buoy_surface)
                frames.append(
                    {
                        "t_s": round(time, 6),
                        "boom": boom.tolist(),
                        "lines": lines,
                        "screen_force_N": round(float(drag.sum()), 1),
                        "max_net_axial_N": round(float(axial.max()), 1),
                        "max_surge_m": round(float(np.abs(q).max()), 3),
                    }
                )
            if n == duration * hz:
                break
            force = drag + coupling[:, 1]
            np.add.at(force, station, reactions[:, 1])
            v += dt * force / inertia
            q += dt * v
            ramp_next = 0.5 - 0.5 * math.cos(math.pi * min(1.0, (elapsed + dt) / ramp_time))
            next_eye = rig.advance(
                mooring_loads,
                buoy_surface,
                ramp * (cfg["current_mps"] + speed[count:]),
                buoy_vertical,
                dt,
            )
            shoreward = np.concatenate((rest[:, 1] + q, rest[station, 1] + next_eye[:, 1]))
            phase = np.cos(k * shoreward - omega * (time + dt))
            speed = orbital * phase
            surface = ramp_next * amplitude * phase
            vz = (surface[:count] - z) / dt
            z = surface[:count]
            buoy_vertical = (surface[count:] - buoy_surface) / dt
            buoy_surface = surface[count:]
            if (
                not np.isfinite(next_eye).all()
                or np.max(np.abs(v)) > 50
                or np.max(np.abs(rig.velocity)) > 50
            ):
                raise ArithmeticError(f"Integration unstable at t = {time} s")
            mooring_loads = moorings.step(eyes(rig.eye), rig.velocity, elapsed, dt)
            rig.eye = next_eye
    for i, leg in enumerate(legs):
        leg.update({key: round(float(values[i]), 1) for key, values in peak.items()})
        leg["anchor_local_m"] = leg.pop("anchor").round(3).tolist()
        del leg["sign"]
    return {
        "case": cfg["case"],
        "title": cfg["title"],
        "fps": FPS,
        "depth_m": median,
        "wave": wave,
        "current_mps": cfg["current_mps"],
        "wind_mps": cfg["wind_mps"],
        "blocked_fraction": fraction,
        "reach": path["frame"],
        "route": {
            "description": path["plan"]["description"],
            "length_m": round(float(path["chainage"][-1] - path["chainage"][0]), 3),
            "node_spacing_m": path["plan"]["node_spacing_m"],
            "first_chainage_m": round(float(path["chainage"][0]), 3),
            "depth_m": depth.tolist(),
            "legs": legs,
            "peak_net_axial_N": round(peak_axial, 1),
        },
        "assumptions": cfg,
        "numerics": {
            "warmup_s": warmup,
            "ramp_s": ramp_time,
            "screen_dt_s": dt,
            "max_moordyn_dt_s": max_line_step,
            "moordyn_bed_m": floor,
        },
        "frames": frames,
    }


def annotate(rig: Buoys, cfg: dict, lines: list[dict], boom: np.ndarray, surface: np.ndarray):
    c = cfg["bridle"]
    immersion = immersed_fraction(
        surface - rig.eye[:, 2] - c["eye_below_center_m"], c["float_height_m"]
    )
    for i, line in enumerate(lines):
        eye = line["nodes"][-1]
        if abs(rig.eye[i, 2] - eye[2]) > 0.00051:
            raise ValueError("Mooring endpoint and buoy eye diverged")
        x, y, z = boom[rig.station[i]]
        line["buoy_center"] = [*eye[:2], round(eye[2] + c["eye_below_center_m"], 3)]
        line["immersed_fraction"] = round(float(immersion[i]), 4)
        line["buoy_surface_z_m"] = round(float(surface[i]), 4)
        line["contact_N"] = round(float(rig.contact[i]), 1)
        for j, key in enumerate(("bridle_upper", "bridle_lower")):
            post = [float(x), float(y), round(float(z + rig.attached_z[j]), 3)]
            fitting = [*eye[:2], round(eye[2] + rig.span, 3)] if j == 0 else eye
            line[key] = [post, fitting]
            line[key + "_N"] = round(float(rig.tension[i, j]), 1)


def section(result: dict, first: int | None = None) -> dict:
    """Cut one 100 m stretch with the pilot's six-leg pattern for the detailed viewer.

    The stretch keeps the pilot's whole-metre stations. Every other leg is thinned for drawing.
    """
    plan = result["route"]
    nodes = round(SECTION_M / plan["node_spacing_m"])
    middle = (len(result["frames"][0]["boom"]) - 1) // 2
    first = middle - nodes // 2 if first is None else first
    wanted = [(first + nodes * j // 4, "offshore") for j in range(5)]
    wanted.append((first + nodes // 2, "inshore"))
    index = {(leg["node"], leg["side"]): i for i, leg in enumerate(plan["legs"])}
    if any(key not in index for key in wanted):
        raise ValueError("This stretch lacks the pilot's five offshore legs and one inshore leg")
    chosen = [index[key] for key in wanted]
    names = ("O1", "O2", "O3", "O4", "O5", "I1")
    others = [i for i in range(len(plan["legs"])) if i not in chosen]
    stations = np.arange(nodes + 1) * plan["node_spacing_m"]
    frames = []
    for frame in result["frames"]:
        boom = np.array(frame["boom"])
        cut = boom[first : first + nodes + 1].copy()
        if np.abs(cut[:, 0] - stations).max() > 0.005:
            raise ValueError("This stretch is not aligned with the viewer's stations")
        cut[:, 0] = stations
        lines = []
        for i, name in zip(chosen, names, strict=True):
            line = {**frame["lines"][i], "id": name}
            for key in ("bridle_upper", "bridle_lower"):
                post, fitting = line[key]
                at = float(stations[plan["legs"][i]["node"] - first])
                line[key] = [[at, *post[1:]], fitting]
            lines.append(line)
        frames.append(
            {
                **frame,
                "boom": cut.tolist(),
                "lines": lines,
                "route": {
                    "boom": boom.round(2).tolist(),
                    "lines": [
                        {
                            "nodes": np.round(frame["lines"][i]["nodes"][::3], 2).tolist(),
                            "buoy": frame["lines"][i]["buoy_center"],
                            "post": frame["lines"][i]["bridle_upper"][0],
                            "tension_N": frame["lines"][i]["tension_N"],
                        }
                        for i in others
                    ],
                },
            }
        )
    return {
        **result,
        "case": f"route-{result['case']}",
        "title": f"Whole barrier · {result['title']}",
        "route": {
            **plan,
            "section_first_node": first,
            "section_legs": [plan["legs"][i]["id"] for i in chosen],
            "other_legs": [plan["legs"][i]["id"] for i in others],
        },
        "frames": frames,
    }


def summary(result: dict) -> list[dict]:
    keys = (
        "id",
        "side",
        "chainage_m",
        "depth_m",
        "depth_source",
        "offset_m",
        "rope_m",
        "chain_m",
        "tension_N",
        "anchor_N",
        "bridle_upper_N",
        "bridle_lower_N",
    )
    rows = []
    for leg in result["route"]["legs"]:
        east, north = leg["anchor_utm16n_m"]
        rows.append(
            {**{key: leg[key] for key in keys}, "anchor_east_m": east, "anchor_north_m": north}
        )
    return rows


def run(name: str = "case1", destination: Path = DESTINATION) -> Path:
    result = simulate(case_config(name))
    destination.mkdir(parents=True, exist_ok=True)
    path = destination / f"{name}.json"
    path.write_text(json.dumps(section(result), allow_nan=False, separators=(",", ":")) + "\n")
    rows = summary(result)
    with (destination / f"{name}-legs.csv").open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", nargs="?", default="case1")
    print(run(parser.parse_args().case))


if __name__ == "__main__":
    main()
