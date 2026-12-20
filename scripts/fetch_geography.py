"""Refresh the mapped features, land relief and seabed cover used as scenery in the 3D viewer.

Each extract is clipped to the bathymetry window. Review the difference and update
data/sources/checksums.sha256 deliberately after replacing a snapshot.
"""

from __future__ import annotations

import argparse
import importlib
import json
import subprocess
import tempfile
import zipfile
from pathlib import Path

import numpy as np
import rasterio
from pyproj import Transformer
from rasterio.windows import from_bounds

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "data" / "site"
USER_AGENT = "site-model-fetch/1.0"
# The ArrecifeSAM window in EPSG:32616, as west, south, east, north.
WINDOW = (466918, 2255108, 469738, 2257660)
OVERPASS = "https://overpass-api.de/api/interpreter"
DEM = (
    "https://copernicus-dem-30m.s3.amazonaws.com/Copernicus_DSM_COG_10_N20_00_W088_00_DEM/"
    "Copernicus_DSM_COG_10_N20_00_W088_00_DEM.tif"
)
BENTHIC = "https://ndownloader.figshare.com/files/33891203"
BENTHIC_SHA256 = "92919c1bcea58b366d096cd8beef5b5c361fc1dc4e3a95af93ba1e4734fc14b5"
KEEP = {
    "building": ("building", "building:levels", "height", "name"),
    "highway": ("highway", "surface", "name"),
    "natural": ("natural", "water", "name"),
    "leisure": ("leisure", "name"),
    "place": ("place", "name", "name:en"),
    "tourism": ("tourism", "name"),
}
LEISURE = {"swimming_pool"}
NATURAL = {"coastline", "beach", "wood", "scrub", "water", "tree"}


def bounds() -> tuple[float, float, float, float]:
    """The window's enclosing longitude and latitude box."""
    back = Transformer.from_crs("EPSG:32616", "EPSG:4326", always_xy=True)
    west, south, east, north = WINDOW
    lon, lat = back.transform([west, west, east, east], [south, north, south, north])
    return min(lon), min(lat), max(lon), max(lat)


def download(url: str, path: Path, *fields: str) -> None:
    subprocess.run(
        ["curl", "-fsSL", "--retry", "4", "-A", USER_AGENT, *fields, "-o", str(path), url],
        check=True,
    )


def features(cache: Path) -> dict:
    west, south, east, north = bounds()
    box = f"({south:.4f},{west:.4f},{north:.4f},{east:.4f})"
    query = (
        "[out:json][timeout:90];("
        + "".join(f'way["{key}"]{box};' for key in ("building", "highway", "natural", "leisure"))
        + f'node["place"]{box};node["natural"="tree"]{box};node["tourism"]["name"]{box};'
        + ");out body geom;"
    )
    raw = cache / "overpass.json"
    if not raw.is_file():
        download(OVERPASS, raw, "--data-urlencode", "data=" + query)
    data = json.loads(raw.read_text())
    result = []
    for element in data["elements"]:
        tags = element.get("tags", {})
        kind = next((k for k in KEEP if k in tags), None)
        if (
            kind is None
            or (kind == "natural" and tags["natural"] not in NATURAL)
            or (kind == "leisure" and tags["leisure"] not in LEISURE)
        ):
            continue
        if element["type"] == "node":
            geometry = {"type": "Point", "coordinates": [element["lon"], element["lat"]]}
        else:
            line = [[p["lon"], p["lat"]] for p in element["geometry"]]
            closed = line[0] == line[-1] and len(line) > 3
            area = closed and kind != "highway" and tags.get("natural") != "coastline"
            geometry = (
                {"type": "Polygon", "coordinates": [line]}
                if area
                else {"type": "LineString", "coordinates": line}
            )
        result.append(
            {
                "type": "Feature",
                "id": f"{element['type']}/{element['id']}",
                "properties": {k: tags[k] for k in KEEP[kind] if k in tags},
                "geometry": geometry,
            }
        )
    result.sort(key=lambda f: str(f["id"]))
    return {
        "type": "FeatureCollection",
        "attribution": "© OpenStreetMap contributors | ODbL 1.0 | https://www.openstreetmap.org/copyright",
        "osm_base": data["osm3s"]["timestamp_osm_base"],
        "features": result,
    }


def relief(path: Path) -> None:
    west, south, east, north = bounds()
    with rasterio.Env(GDAL_HTTP_USERAGENT=USER_AGENT), rasterio.open("/vsicurl/" + DEM) as source:
        window = from_bounds(west, south, east, north, source.transform)
        window = window.round_offsets().round_lengths()
        profile = source.profile
        profile.update(
            width=window.width,
            height=window.height,
            transform=source.window_transform(window),
            compress="deflate",
            tiled=False,
        )
        for key in ("blockxsize", "blockysize"):
            profile.pop(key, None)
        with rasterio.open(path, "w", **profile) as output:
            output.write(source.read(1, window=window), 1)


def cover(cache: Path) -> dict:
    from shapely.geometry import box

    # Only the development shell carries geopandas.
    geopandas = importlib.import_module("geopandas")

    archive = cache / "Benthic_cover.zip"
    if not archive.is_file():
        download(BENTHIC, archive)
    digest = subprocess.run(
        ["sha256sum", str(archive)], check=True, capture_output=True, text=True
    ).stdout.split()[0]
    if digest != BENTHIC_SHA256:
        raise ValueError("The benthic cover archive differs from the recorded release")
    with zipfile.ZipFile(archive) as bundle:
        bundle.extractall(cache / "benthic")
    (shapefile,) = (cache / "benthic").rglob("*.shp")
    area = box(*bounds())
    table = geopandas.read_file(shapefile, bbox=area.bounds)
    table = table[table.Class_ID != 0][["Class_ID", "Class_Name", "geometry"]]
    table["geometry"] = table.geometry.intersection(area)
    table = table[~table.geometry.is_empty].sort_values("Class_ID", kind="stable")
    data = json.loads(table.to_json(drop_id=True))

    def trim(value):
        if isinstance(value, list):
            return [trim(v) for v in value]
        return round(value, 7)

    for feature in data["features"]:
        feature["geometry"]["coordinates"] = trim(feature["geometry"]["coordinates"])
    return {
        "type": "FeatureCollection",
        "attribution": (
            "Cerdeira-Estrada et al. (2022), CONABIO, Benthic coverage map of the marine "
            "ecosystems in Mexican Caribbean, v2, doi:10.6084/m9.figshare.16728190.v2"
        ),
        "features": data["features"],
    }


def write(path: Path, data: dict) -> None:
    path.write_text(json.dumps(data, separators=(",", ":"), allow_nan=False) + "\n")
    print(path.relative_to(ROOT), len(data["features"]), "features")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("layers", nargs="*", default=["features", "relief", "cover"])
    parser.add_argument("--cache", type=Path, help="Keep and reuse the raw downloads here")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as scratch:
        cache = args.cache or Path(scratch)
        cache.mkdir(parents=True, exist_ok=True)
        for layer in args.layers:
            if layer == "features":
                write(SITE / "features-osm.geojson", features(cache))
            elif layer == "relief":
                relief(SITE / "copernicus-glo30.tif")
                with rasterio.open(SITE / "copernicus-glo30.tif") as check:
                    print("copernicus-glo30.tif", check.shape, float(np.nanmax(check.read(1))))
            elif layer == "cover":
                write(SITE / "benthic-cover-conabio.geojson", cover(cache))
            else:
                parser.error(f"Unknown layer {layer}")


if __name__ == "__main__":
    main()
