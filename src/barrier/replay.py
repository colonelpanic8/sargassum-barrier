"""Bundle the sampled MoorDyn cases and the viewer as an offline HTML document."""

import base64
import json
import math
import re
import zlib
from html import escape
from pathlib import Path
from typing import TypeGuard

SOURCE = Path("data/derived/sim")
IRREGULAR = Path("data/derived/irregular/replay.json")
PEAKS = Path("data/derived/peaks")
HEAVE = Path("data/derived/freeboard/case1.json")
REPORT = Path("reports/replay.html")
TEMPLATE = Path(__file__).with_suffix(".html")
RIG_FIELDS = {"buoy_center", "bridle_upper", "bridle_lower", "bridle_upper_N", "bridle_lower_N"}


def _number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _point(value: object) -> TypeGuard[list[float]]:
    return isinstance(value, list) and len(value) == 3 and all(map(_number, value))


def _check_rig(line: dict, posts: dict, cfg: dict, where: str) -> None:
    lower = line["nodes"][-1]
    center = line.get("buoy_center")
    if not _point(center):
        raise ValueError(f"{where}: missing or invalid buoy center")
    rig = cfg["bridle"]
    for key in ("tension_N", "anchor_N", "bridle_upper_N", "bridle_lower_N"):
        if not _number(line.get(key)) or line[key] < 0:
            raise ValueError(f"{where}: expected a finite nonnegative {key}")
    post = None
    for name, height, offset in (
        ("bridle_lower", -cfg["draft_m"], -rig["eye_below_center_m"]),
        ("bridle_upper", cfg["freeboard_m"], rig["eye_above_center_m"]),
    ):
        segment = line.get(name)
        if not isinstance(segment, list) or len(segment) != 2 or not all(map(_point, segment)):
            raise ValueError(f"{where}: expected two 3D points for {name}")
        eye = segment[1]
        if name == "bridle_lower" and eye != lower:
            raise ValueError(f"{where}: mooring rope must connect to the lower eye")
        if name == "bridle_upper" and eye == lower:
            raise ValueError(f"{where}: upper and lower bridle legs must use separate eyes")
        if eye[:2] != center[:2] or abs(eye[2] - center[2] - offset) > 0.00051:
            raise ValueError(f"{where}: {name} eye misplaced on the buoy stem")
        x, y, z = segment[0]
        if post is None:
            post = posts.get(x)
        if not post or post[:2] != [x, y] or abs(post[2] + height - z) > 0.00051:
            raise ValueError(f"{where}: {name} is detached from the net post")


def _read_case(path: Path) -> dict:
    return _check_case(json.loads(path.read_text()), path)


def _check_case(case: dict, path: Path) -> dict:
    wave = case.get("wave", {})
    if wave.get("kind") == "directional":
        components = wave.get("components")
        if not components or any(
            not isinstance(c, list)
            or len(c) != 5
            or not all(isinstance(v, (int, float)) for v in c)
            for c in components
        ):
            raise ValueError(
                f"{path}: expected directional components [amplitude, kx, ky, omega, phase]"
            )
    frames = case["frames"]
    if len(frames) < 2 or any(a["t_s"] >= b["t_s"] for a, b in zip(frames, frames[1:])):
        raise ValueError(f"{path}: expected increasing sample times")

    # The viewer follows each line by its index across the entire case.
    ids = [line["id"] for line in frames[0]["lines"]]
    if not ids or len(set(ids)) != len(ids):
        raise ValueError(f"{path}: expected unique mooring IDs")
    cfg = case.get("assumptions", {})
    rigged = "bridle" in cfg or bool(RIG_FIELDS.intersection(frames[0]["lines"][0]))
    if rigged:
        dimensions = (
            "eye_above_center_m",
            "eye_below_center_m",
            "float_diameter_m",
            "float_height_m",
            "diameter_m",
            "length_m",
        )
        rig = cfg.get("bridle")
        if not isinstance(rig, dict) or any(
            not _number(rig.get(k)) or rig[k] <= 0 for k in dimensions
        ):
            raise ValueError(f"{path}: invalid or missing buoy and bridle dimensions")
        if any(not _number(cfg.get(k)) or cfg[k] <= 0 for k in ("draft_m", "freeboard_m")):
            raise ValueError(f"{path}: invalid or missing post dimensions")
        separation = rig["eye_above_center_m"] + rig["eye_below_center_m"]
        if rig["length_m"] <= abs(cfg["draft_m"] + cfg["freeboard_m"] - separation) / 2:
            raise ValueError(f"{path}: bridle too short to reach the buoy eyes")
        if rig["eye_above_center_m"] <= rig["float_height_m"]:
            raise ValueError(f"{path}: the upper eye must be above the top float")
        if rig["eye_below_center_m"] <= rig["float_height_m"]:
            raise ValueError(f"{path}: the eye must be below the bottom float")
    for frame in frames:
        if [line["id"] for line in frame["lines"]] != ids:
            raise ValueError(f"{path}: moorings changed at {frame['t_s']} s")
        posts = {}
        if rigged:
            boom = frame.get("boom")
            if not isinstance(boom, list) or not boom or not all(map(_point, boom)):
                raise ValueError(f"{path}: invalid net post geometry at {frame['t_s']} s")
            posts = {point[0]: point for point in boom}
        for line in frame["lines"]:
            if not isinstance(line.get("nodes"), list) or not all(map(_point, line["nodes"])):
                raise ValueError(f"{path}: invalid mooring nodes on {line['id']}")
            if (
                type(line.get("chain_end")) is not int
                or not 0 < line["chain_end"] < len(line["nodes"]) - 1
            ):
                raise ValueError(f"{path}: invalid chain endpoint on {line['id']}")
            if rigged:
                _check_rig(line, posts, cfg, f"{path} at {frame['t_s']} s on {line['id']}")
            elif RIG_FIELDS.intersection(line):
                raise ValueError(f"{path}: buoy rig changed at {frame['t_s']} s")
        if rigged and len({tuple(line["nodes"][-1]) for line in frame["lines"]}) != len(ids):
            raise ValueError(f"{path}: mooring lines must use distinct buoy eyes")
    return case


def _encode(value: dict | list[dict]) -> str:
    data = json.dumps(value, allow_nan=False, separators=(",", ":")).encode()
    return base64.b64encode(zlib.compress(data, level=9)).decode("ascii")


def _options(cases: list[dict]) -> str:
    return "".join(
        f'<option value="{escape(item["case"])}">{escape(item["title"])}</option>' for item in cases
    )


def _catalog(cases: list[dict]) -> tuple[str, str]:
    """Keep each long-run excerpt independently decodable by its state and seed."""
    peaks = []
    blocks = []
    for path in sorted(PEAKS.glob("*.json")):
        if not re.fullmatch(r"[a-d]-[0-9]+", path.stem):
            continue
        case = _read_case(path)
        state, seed = path.stem.split("-")
        if case["case"] != f"swan-{state}" or str(case["seed"]) != seed:
            raise ValueError(f"{path}: state or seed differs from the replay link")
        peaks.append(f'<option value="{path.stem}">{escape(case["title"])}</option>')
        blocks.append(
            f'<script type="application/octet-stream" data-peak="{path.stem}">{_encode(case)}</script>'
        )
    base = _options(cases)
    if not peaks:
        return base, ""
    menu = (
        f'<optgroup label="Short runs">{base}</optgroup>'
        f'<optgroup label="30-minute runs · peak excerpts">{"".join(peaks)}</optgroup>'
    )
    return menu, "\n".join(blocks)


def _navigation(source: Path, output: Path, cases: list[dict], linked: bool) -> str:
    """Only public reports have neighbouring site pages."""
    if source == SOURCE and output.resolve() == REPORT.resolve():
        back, label = "../index.html", "All reports"
        player = "three.html?case="
        next_link = '<a href="limits.html">Load thresholds <span aria-hidden="true">→</span></a>'
    elif linked and output.parent.resolve() == (REPORT.parent / "crossings").resolve():
        wet = cases[0]["crossing"]["metric"] == "freeboard"
        back = "../limits.html#wet" if wet else "../limits.html"
        label = "Freeboard scenarios" if wet else "Load thresholds"
        player = f"../three.html?case={escape(output.stem)}-"
        next_link = ""
    else:
        return ""
    return (
        '<nav class="report-nav" aria-label="Report navigation">'
        f'<a href="{back}"><span aria-hidden="true">←</span> {label}</a>'
        f'<a id="in-three" data-player="{player}" href="{player}{escape(cases[0]["case"])}">'
        f"Three.js ↗</a>{next_link}</nav>"
    )


def render(source: Path = SOURCE, output: Path = REPORT, *, linked: bool = False) -> Path:
    """Keep every sampled value, including all the chain and rope node positions."""
    paths = sorted(source.glob("*.json"), key=lambda p: (p.stem != "case1", p.name))
    if not paths:
        raise FileNotFoundError(f"No simulation cases in {source}")
    if source == SOURCE and IRREGULAR.is_file():
        paths.append(IRREGULAR)
    if source == SOURCE and HEAVE.is_file():
        paths.append(HEAVE)
    cases = [_read_case(path) for path in paths]
    menu, blocks = _catalog(cases) if source == SOURCE else (_options(cases) if linked else "", "")
    page = TEMPLATE.read_text().replace("__REPLAY_DATA__", _encode(cases))
    page = page.replace("__SITE_NAV__", _navigation(source, output, cases, linked))
    page = page.replace("__PEAK_DATA__", blocks).replace("__SCENARIO_OPTIONS__", menu)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(page, encoding="utf-8")
    return output


if __name__ == "__main__":
    print(render())
