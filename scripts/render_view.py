"""Render a copied inspection URL locally using its recorded frame and the Blender rig."""

import argparse
import base64
import json
import math
import re
import sys
import zlib
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parents[1]
CASES = ROOT / "reports/assets/cases"
MODELS = {
    "case1": "waterline.blend",
    "swan-d": "irregular.blend",
    "heave-case1": "free-heave.blend",
}
LEGS = {"O1", "O2", "O3", "O4", "O5", "I1"}
LAYERS = set(
    "bed rafts net edge posts floats buoys hardware upper lower rope chain anchors "
    "land route places contours soundings coverage".split()
)


def case_path(case):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", case):
        raise ValueError("Invalid case ID")
    path = CASES / f"{case}.js"
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"Unknown case {case}")
    return path


def load_case(case):
    """The callback key identifies the file. Some internal IDs recur across exports."""
    path = case_path(case)
    if path.stat().st_size > 2 * 1024**2:
        raise ValueError("Oversized case asset")
    text = path.read_text(encoding="ascii").strip()
    header = f'acceptBarrierCase("{case}","'
    if not text.startswith(header) or not text.endswith('");'):
        raise ValueError("Invalid case callback")
    try:
        data = base64.b64decode(text[len(header) : -3], validate=True)
        stream = zlib.decompressobj()
        raw = stream.decompress(data, 8 * 1024**2)
        if not stream.eof or stream.unused_data:
            raise ValueError("Expected one complete case payload")
        run = json.loads(raw)
    except (ValueError, zlib.error) as exc:
        raise ValueError(f"Invalid case payload for {case}") from exc
    if (
        not isinstance(run, dict)
        or run.get("fps") != 24
        or not isinstance(run.get("frames"), list)
        or not run["frames"]
    ):
        raise ValueError("Expected a 24 Hz replay")
    return run


def options(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url", help="Quoted Share view URL with camera coordinates")
    parser.add_argument("--output", type=Path, default=Path("build/inspection.png"))
    parser.add_argument("--width", type=int, default=1600)
    parser.add_argument("--samples", type=int, default=36)
    parser.add_argument("--cuda", action="store_true", help="Use a local CUDA device for Cycles")
    args = parser.parse_args(argv)
    query = parse_qs(urlsplit(args.url).query, keep_blank_values=True, max_num_fields=64)

    def get(key, default=""):
        return query.get(key, [default])[0]

    args.case = get("case", "case1")
    case_path(args.case)
    if not get("camera"):
        raise ValueError("Copy a Share view URL containing the six camera coordinates")
    coords = tuple(map(float, get("camera").split(",")))
    if (
        len(coords) != 6
        or not all(abs(n) < 500 for n in coords)
        or math.dist(coords[:3], coords[3:]) <= 0.25
    ):
        raise ValueError("Expected six finite camera coordinates and a distinct target")
    x, y, z, tx, ty, tz = coords
    args.eye, args.target = (x, -z, y), (tx, -tz, ty)
    aspect = float(get("aspect", "1.6"))
    if not 0.1 <= aspect <= 10 or not 16 <= args.width <= 16384 or args.samples < 1:
        raise ValueError("Invalid aspect, width or sample count")
    args.height = round(args.width / aspect)
    if not 4 <= args.height <= 16384 or args.output.suffix.lower() != ".png":
        raise ValueError("Expected a PNG output with height between 4 and 16384 pixels")
    args.frame = int(get("frame")) if "frame" in query else None
    args.leg = get("leg", "O3")
    args.water = int(get("water", "0"))
    args.solo = int(get("solo", "0"))
    if args.leg not in LEGS or args.water not in (0, 1, 2) or args.solo not in (0, 1):
        raise ValueError("Expected leg O1–O5 or I1, water 0–2 and solo 0 or 1")
    args.hide = set(filter(None, get("hide").split(",")))
    if args.hide - LAYERS:
        raise ValueError(f"Unknown hidden layers {sorted(args.hide - LAYERS)}")
    return args


def layer(name):
    leg, _, part = name.partition(" • ")
    if leg in LEGS:
        if part in {"eye", "upper eye", "upper pin", "lower pin"}:
            return "hardware"
        if part in {"chain", "rope", "bridle_upper", "bridle_lower"}:
            return part.removeprefix("bridle_")
        return "buoys"
    if name == "Schematic bottom":
        return "bed"
    if name.startswith("Raft •"):
        return "rafts"
    if name.startswith("Okean-Net •"):
        return "net"
    if name in {"Top lacing", "Upper cable", "Lower cable", "Leadline"}:
        return "edge"
    if name in {"Supports", "Caps", "Feet", "Collar"} or name.startswith("Band "):
        return "posts"
    if name.startswith(("Lower float", "Upper float")):
        return "floats"
    return None


def cutaway(water, eye, pivot):
    """Match the viewer's horizontal half-plane in Blender world coordinates."""
    direction = eye - pivot
    direction.x += 1e-6
    direction.y -= 1e-6
    direction.z = 0
    direction.normalize()
    tree = water.active_material.node_tree
    node = tree.nodes.new
    link = tree.links.new
    output = next(n for n in tree.nodes if n.type == "OUTPUT_MATERIAL" and n.is_active_output)
    surface = output.inputs["Surface"]
    dot = node("ShaderNodeVectorMath")
    dot.operation = "DOT_PRODUCT"
    dot.inputs[1].default_value = direction
    link(node("ShaderNodeNewGeometry").outputs["Position"], dot.inputs[0])
    mask = node("ShaderNodeMath")
    mask.operation = "GREATER_THAN"
    mask.inputs[1].default_value = pivot.dot(direction) - 0.62
    link(dot.outputs["Value"], mask.inputs[0])
    mix = node("ShaderNodeMixShader")
    link(mask.outputs[0], mix.inputs[0])
    link(surface.links[0].from_socket, mix.inputs[1])
    link(node("ShaderNodeBsdfTransparent").outputs[0], mix.inputs[2])
    link(mix.outputs[0], surface)


def enable_cuda(scene):
    import bpy

    prefs = bpy.context.preferences.addons["cycles"].preferences
    prefs.compute_device_type = "CUDA"
    prefs.refresh_devices()
    for device in prefs.devices:
        device.use = device.type == "CUDA"
    if not any(d.use for d in prefs.devices):
        raise RuntimeError("No CUDA device available")
    scene.cycles.device = "GPU"


def configure(scene, args):
    import bpy
    from mathutils import Vector

    sys.path.insert(0, str(ROOT / "scripts"))
    from pose_view import pose

    run = load_case(args.case)
    native = args.case in MODELS
    index = args.frame
    if index is None:
        index = scene.frame_current - 1 if native else 0
    if not 0 <= index < len(run["frames"]):
        raise ValueError(f"Frame must be between 0 and {len(run['frames']) - 1} for {args.case}")
    show_rafts = (
        args.water == 1
        and "rafts" not in args.hide
        and run["blocked_fraction"] > 0
        and "heave" not in run["assumptions"]
    )
    pose(scene, run, index, native, args.water != 2, show_rafts)
    data = bpy.data.cameras.new("Inspection")
    data.sensor_fit = "VERTICAL"
    data.lens = data.sensor_height / (2 * math.tan(math.radians(19)))
    data.clip_start = 0.025
    data.clip_end = max(560, 3.5 * math.dist(args.eye, args.target))
    camera = bpy.data.objects.new("Inspection", data)
    scene.collection.objects.link(camera)
    scene.camera = camera
    camera.location = args.eye
    direction = Vector(args.target) - camera.location
    if not direction.xy.length:
        direction.y = 1e-4 * direction.length
    camera.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()

    lower = scene.objects[f"{args.leg} • bridle_lower"]
    pivot = lower.matrix_world @ lower.data.splines[0].points[0].co.xyz
    for obj in scene.objects:
        leg = obj.name.partition(" • ")[0]
        if obj.name.startswith("Water •"):
            obj.hide_render = args.water == 2
            if args.water == 0:
                cutaway(obj, camera.location, pivot)
        elif (
            obj.name == "Top edge to incident surface"
            or (obj.name.startswith("Raft •") and not show_rafts)
            or layer(obj.name) in args.hide
            or (args.solo and leg in LEGS and leg != args.leg)
        ):
            obj.hide_render = True

    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    if args.cuda:
        enable_cuda(scene)
    scene.cycles.samples = args.samples
    scene.render.resolution_percentage = 100
    scene.render.resolution_x = args.width
    scene.render.resolution_y = args.height
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = str(args.output.resolve())


def main():
    import bpy

    args = options(sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else [])
    model = MODELS.get(args.case, MODELS["case1"])
    bpy.ops.wm.open_mainfile(filepath=str(ROOT / "models" / model), use_scripts=False)
    scene = bpy.context.scene
    configure(scene, args)
    args.output.parent.mkdir(exist_ok=True, parents=True)
    bpy.ops.render.render(write_still=True)


if __name__ == "__main__":
    main()
