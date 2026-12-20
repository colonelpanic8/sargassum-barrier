"""Package the offline Three.js player with a separate, local script for each saved case."""

import argparse
import base64
import gzip
import json
import re
import zlib
from html.parser import HTMLParser
from pathlib import Path

from . import replay

VIEW = Path(__file__).with_name("three")
REPORT = Path("reports/three.html")
CROSSINGS = Path("reports/crossings")
ROUTE = Path("data/derived/route")
RELEASES = Path("data/derived/failure")
LIMITS = Path("data/limits.json")
REGULAR = ("case1", "calm", "shorter", "clean", "blocked")
GROUPS = {"anchor": "Anchor load", "axial": "Net tension", "freeboard": "Freeboard"}
PATH_NAMES = {
    "height_T5": "5 s waves",
    "height_T8": "8 s waves",
    "current": "Shoreward current",
    "reverse_current": "Seaward current alone",
    "opposing_current": "Opposing current",
    "combined": "Combined · 20% blocked",
    "combined_blocked": "Combined · 60% blocked",
    "no_waves": "No waves",
    "one_metre": "1 m waves",
    "two_metres": "2 m · 25 m written rope",
    "sketch_two_metres": "2 m · 30 m sketch rope",
    "heavy_blockage": "1 m waves · 60% blocked",
    "reverse": "Seaward current",
}


class _Samples(HTMLParser):
    """Read only the binary samples element, without executing any report code."""

    def __init__(self):
        super().__init__()
        self.blocks: list[str] = []
        self.active = False

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == "script" and attributes.get("id") == "samples":
            if attributes.get("type") != "application/octet-stream":
                raise ValueError("invalid samples type")
            self.active = True
            self.blocks.append("")

    def handle_data(self, data):
        if self.active:
            self.blocks[-1] += data

    def handle_endtag(self, tag):
        if tag == "script":
            self.active = False


def _paired_cases(path: Path, metric: str) -> list[dict]:
    parser = _Samples()
    try:
        parser.feed(path.read_text(encoding="utf-8"))
        parser.close()
        if parser.active or len(parser.blocks) != 1:
            raise ValueError("expected one complete samples element")
        binary = base64.b64decode("".join(parser.blocks[0].split()), validate=True)
        decoder = zlib.decompressobj()
        payload = decoder.decompress(binary)
        if not decoder.eof or decoder.unused_data:
            raise ValueError("incomplete or trailing compressed data")
        cases = json.loads(payload)
    except (ValueError, zlib.error) as exc:
        raise ValueError(f"{path}: invalid replay samples ({exc})") from exc

    if (
        not isinstance(cases, list)
        or len(cases) != 2
        or not all(isinstance(c, dict) for c in cases)
    ):
        raise ValueError(f"{path}: expected two replay cases")
    sides = {}
    for case in cases:
        side = case.get("case")
        if side not in ("above", "below") or side in sides:
            raise ValueError(f"{path}: expected one above and one below case")
        event = case.get("crossing")
        if not isinstance(event, dict) or event.get("metric") != metric:
            raise ValueError(f"{path}: crossing metric does not match the filename")
        value, level = event.get("value"), event.get("reference")
        if not replay._number(value) or not replay._number(level):
            raise ValueError(f"{path}: missing or nonfinite crossing values")
        crossed = value <= level if metric == "freeboard" else value >= level
        if crossed != (side == "above"):
            raise ValueError(f"{path}: {side} is on the wrong side of the reference")
        # A paired export can predate the introduction of distinct bridle eyes.
        rig = case.get("assumptions", {}).get("bridle")
        if rig is not None and (
            not isinstance(rig, dict)
            or not replay._number(rig.get("eye_above_center_m"))
            or rig["eye_above_center_m"] <= 0
        ):
            raise ValueError(f"{path}: rebuild this crossing with separate buoy eyes")
        sides[side] = case
    if sides["above"]["crossing"]["reference"] != sides["below"]["crossing"]["reference"]:
        raise ValueError(f"{path}: reference differs between cases")
    return [sides["above"], sides["below"]]


def catalog(*, include_peaks: bool = True) -> dict[str, dict[str, str]]:
    """Keep each original case intact. The menu ID disambiguates repeated internal case names."""
    items: dict[str, dict[str, str]] = {}

    def add(key: str, group: str, case: dict, prefix: str = ""):
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", key) or key in items:
            raise ValueError(f"Unsafe or duplicate case ID: {key}")
        title = case.get("title")
        frames = case.get("frames")
        if (
            not isinstance(title, str)
            or not title.strip()
            or not isinstance(frames, list)
            or len(frames) < 2
        ):
            raise ValueError(f"{key}: expected a case title and replay frames")
        if prefix:
            title = title.removeprefix("First ").removeprefix("Last ").replace(" · ", " ", 1)
        items[key] = {"title": prefix + title, "group": group, "data": replay._encode(case)}

    regular = {path.stem: path for path in replay.SOURCE.glob("*.json")}
    for key in (*REGULAR, *sorted(regular.keys() - set(REGULAR))):
        if key in regular:
            case = replay._read_case(regular[key])
            if case["case"] != key:
                raise ValueError(f"{regular[key]}: case ID differs from filename")
            add(key, "Regular waves", case)
    for path in sorted(ROUTE.glob("*.json")):
        case = replay._read_case(path)
        if case["case"] != f"route-{path.stem}" or "route" not in case:
            raise ValueError(f"{path}: expected a whole-route section of {path.stem}")
        add(case["case"], "Whole barrier", case)
    for path, key, group in (
        (replay.IRREGULAR, "swan-d", "Directional waves"),
        (replay.HEAVE, "heave-case1", "Free heave"),
    ):
        if path.is_file():
            case = replay._read_case(path)
            if case["case"] != key:
                raise ValueError(f"{path}: expected case {key}")
            add(key, group, case)
    rig = replay.IRREGULAR.with_name("rig.json")
    if rig.is_file() and "swan-d" in items:
        detail = replay._read_case(rig)
        water = replay._read_case(replay.IRREGULAR)
        if (
            detail["case"] != water["case"]
            or detail["seed"] != water["seed"]
            or {**detail["frames"][-1], "t_s": 0} != water["frames"][0]
        ):
            raise ValueError("The film's two directional excerpts do not join")
        add("swan-d-rig", "Directional waves", detail, "Buoy close-up · ")

    if include_peaks:
        for path in sorted(replay.PEAKS.glob("*.json")):
            match = re.fullmatch(r"([a-d])-([0-9]+)", path.stem)
            if not match:
                continue
            case = replay._read_case(path)
            if case["case"] != f"swan-{match[1]}" or str(case.get("seed")) != match[2]:
                raise ValueError(f"{path}: peak state or seed differs from filename")
            add(path.stem, "Peak excerpts", case)

    for path in sorted(CROSSINGS.glob("*.html")):
        metric, _, name = path.stem.partition("-")
        if metric not in GROUPS:
            continue
        if not re.fullmatch(r"[A-Za-z0-9_]+", name):
            raise ValueError(f"{path}: invalid crossing ID")
        prefix = PATH_NAMES.get(name, name.replace("_", " ").capitalize()) + " · "
        for case in _paired_cases(path, metric):
            add(f"{path.stem}-{case['case']}", GROUPS[metric], case, prefix)
    for path in sorted(RELEASES.glob("release-*.json.gz")):
        key = path.name.removesuffix(".json.gz")
        case = replay._check_case(json.loads(gzip.decompress(path.read_bytes())), path)
        events = case.get("failure", {}).get("releases")
        if case["case"] != key or not events:
            raise ValueError(f"{path}: expected at least one anchor release in case {key}")
        add(key, "Anchor release what-if", case)
    if not items:
        raise FileNotFoundError("No saved replay cases found")
    return items


def _json(value: object) -> str:
    return (
        json.dumps(value, allow_nan=False, separators=(",", ":"))
        .replace("<", r"\u003c")
        .replace(">", r"\u003e")
        .replace("&", r"\u0026")
    )


def render(output: Path = REPORT, *, include_peaks: bool = True) -> Path:
    template = (VIEW / "viewer.html").read_text(encoding="utf-8")
    tokens = (
        "__THREE_CATALOG__",
        "__THREE_LIMITS__",
        "__THREE_ASSEMBLY__",
        "__THREE_SITE__",
        "__THREE_ROUTE__",
        "__THREE_SEA__",
        "__THREE_VIEWER__",
    )
    for token in tokens:
        if template.count(token) != 1:
            raise ValueError(f"Expected exactly one {token} in viewer.html")
    parts = {
        "__THREE_ASSEMBLY__": (VIEW / "assembly.js").read_text(encoding="utf-8"),
        "__THREE_SITE__": (VIEW / "site.js").read_text(encoding="utf-8"),
        "__THREE_ROUTE__": (VIEW / "route.js").read_text(encoding="utf-8"),
        "__THREE_SEA__": (VIEW / "sea.js").read_text(encoding="utf-8"),
        "__THREE_VIEWER__": (VIEW / "viewer.js").read_text(encoding="utf-8"),
    }
    items = catalog(include_peaks=include_peaks)
    parts["__THREE_CATALOG__"] = _json(
        {key: {"title": item["title"], "group": item["group"]} for key, item in items.items()}
    )
    levels = json.loads(LIMITS.read_text(encoding="utf-8"))["references"]
    parts["__THREE_LIMITS__"] = _json(
        {"anchor": levels["anchor"]["level_N"], "net": levels["axial"]["level_N"]}
    )
    page = re.sub("|".join(tokens), lambda m: parts[m[0]], template)
    directory = output.parent / "assets" / "cases"
    directory.mkdir(parents=True, exist_ok=True)
    for key, item in items.items():
        script = f"acceptBarrierCase({_json(key)},{_json(item['data'])});\n"
        (directory / f"{key}.js").write_text(script, encoding="utf-8")
    output.write_text(page, encoding="utf-8")
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-peaks", action="store_true", help="Omit long-run peak excerpts")
    parser.add_argument("--output", type=Path, default=REPORT)
    args = parser.parse_args()
    print(render(args.output, include_peaks=not args.no_peaks))


if __name__ == "__main__":
    main()
