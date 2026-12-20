"""Offline case delivery, report extraction and menu integrity."""

import base64
import json
import re
import sys
import zlib
from pathlib import Path

import pytest

from barrier import three_view
from barrier.replay import HEAVE, IRREGULAR, PEAKS, SOURCE
from barrier.three_view import CROSSINGS, catalog, render


@pytest.fixture(autouse=True)
def local_files(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(three_view, "VIEW", tmp_path)
    (tmp_path / "assembly.js").write_text(r"const pattern = /\d/;")
    (tmp_path / "site.js").write_text("function createSite(){}")
    (tmp_path / "route.js").write_text("function createRoute(){}")
    (tmp_path / "sea.js").write_text("function ocean(){}")
    (tmp_path / "viewer.js").write_text('const text = "__THREE_CATALOG__";')
    save(
        tmp_path / "data/limits.json",
        dict(references=dict(anchor=dict(level_N=50), axial=dict(level_N=120))),
    )
    (tmp_path / "viewer.html").write_text(
        "<script>const menu = __THREE_CATALOG__;\nconst limits = __THREE_LIMITS__;\n__THREE_ASSEMBLY__\n__THREE_SITE__\n__THREE_ROUTE__\n__THREE_SEA__\n__THREE_VIEWER__</script>"
    )


def sample(key, title="Example"):
    return dict(
        case=key,
        title=title,
        frames=[
            dict(
                t_s=t,
                lines=[dict(id="O1", chain_end=1, nodes=[[0, -20, -7], [0, -10, -4], [0, 0, t]])],
            )
            for t in (0, 1 / 24)
        ],
    )


def save(path: Path, record: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record))


def decoded(data):
    return json.loads(zlib.decompress(base64.b64decode(data, validate=True)))


def pair(metric="anchor"):
    wet = metric == "freeboard"
    low = sample("below", "Last clear · 1 m/s" if wet else "Last below · 1×")
    high = sample("above", "First submerged · 2 m/s" if wet else "First crossing · 2×")
    for case, value in ((high, 0 if wet else 51), (low, 0.3 if wet else 49)):
        case["crossing"] = dict(metric=metric, reference=0 if wet else 50, value=value)
    return [low, high]


def wrapped(blob):
    return f'<script type="application/octet-stream" id="samples">\n{blob}\n</script>'


def block(cases):
    return wrapped(base64.b64encode(zlib.compress(json.dumps(cases).encode())).decode())


def test_cli_only_embeds_metadata_and_preserves_unrelated_assets(monkeypatch):
    case = sample("case1", '</script><script>&"__THREE_VIEWER__')
    save(SOURCE / "case1.json", case)
    save(PEAKS / "d-17.json", {"stale": True})
    output = Path("nested/index.html")
    directory = output.parent / "assets" / "cases"
    directory.mkdir(parents=True)
    untouched = directory / "d-17.js"
    untouched.write_text("previous asset")
    monkeypatch.setattr(sys, "argv", ["three_view", "--no-peaks", "--output", str(output)])
    three_view.main()

    page = output.read_text()
    assert page.count("</script>") == 1
    menu = json.loads(page.splitlines()[0].removeprefix("<script>const menu = ").removesuffix(";"))
    assert menu == {"case1": {"title": case["title"], "group": "Regular waves"}}
    assert "function ocean(){}" in page
    assert r"const pattern = /\d/;" in page
    assert 'const text = "__THREE_CATALOG__";' in page
    assert 'const limits = {"anchor":50,"net":120};' in page
    script = (directory / "case1.js").read_text()
    call = re.fullmatch(r"acceptBarrierCase\((.*)\);\n", script)
    assert call
    key, data = json.loads(f"[{call[1]}]")
    assert key == "case1" and decoded(data) == case
    assert untouched.read_text() == "previous asset"


def test_closeup_and_waterline_join_at_the_same_3d_pose():
    rig: dict = dict(sample("swan-d"), seed=17)
    water: dict = dict(sample("swan-d"), seed=17)
    water["frames"][0] = {**rig["frames"][-1], "t_s": 0}
    save(IRREGULAR.with_name("rig.json"), rig)
    save(IRREGULAR, water)
    menu = catalog(include_peaks=False)
    assert decoded(menu["swan-d-rig"]["data"]) == rig
    assert decoded(menu["swan-d"]["data"]) == water
    water["frames"][0]["lines"][0]["nodes"][-1][1] += 1
    save(IRREGULAR, water)
    with pytest.raises(ValueError, match="do not join"):
        catalog(include_peaks=False)


def test_groups_keep_distinct_ids_and_original_cases():
    save(SOURCE / "case1.json", sample("case1"))
    save(SOURCE / "calm.json", sample("calm"))
    save(IRREGULAR, sample("swan-d"))
    save(HEAVE, sample("heave-case1"))
    excerpt = dict(sample("swan-d", "Sea D · 17"), seed=17)
    save(PEAKS / "d-17.json", excerpt)
    CROSSINGS.mkdir(parents=True)
    names = {
        "anchor-combined": "20%",
        "anchor-combined_blocked": "60%",
        "freeboard-two_metres": "25 m written",
        "freeboard-sketch_two_metres": "30 m sketch",
    }
    for slug in names:
        metric = slug.split("-")[0]
        (CROSSINGS / f"{slug}.html").write_text("<script>void 0</script>" + block(pair(metric)))

    menu = catalog()
    assert list(menu)[:5] == ["case1", "calm", "swan-d", "heave-case1", "d-17"]
    assert len(menu) == 5 + 2 * len(names)
    assert decoded(menu["d-17"]["data"]) == excerpt
    for slug, label in names.items():
        metric = slug.split("-")[0]
        for raw in pair(metric):
            item = menu[f"{slug}-{raw['case']}"]
            assert label in item["title"]
            assert raw["title"].split()[1] in item["title"]
            assert item["group"] == ("Freeboard" if metric == "freeboard" else "Anchor load")
            assert decoded(item["data"]) == raw


@pytest.mark.parametrize(
    "bad",
    [
        "",
        wrapped("!!"),
        wrapped(base64.b64encode(zlib.compress(b"[]") + b"junk").decode()),
        block(pair()) * 2,
        block(pair())[:-9],
    ],
)
def test_bad_sample_block_is_not_silently_dropped(bad):
    CROSSINGS.mkdir(parents=True)
    (CROSSINGS / "anchor-current.html").write_text(bad)
    with pytest.raises(ValueError, match="invalid replay samples"):
        render()
    assert not Path("reports/assets").exists()


@pytest.mark.parametrize(
    "change, error",
    [
        ({"metric": "axial"}, "metric"),
        ({"value": 50}, "wrong side"),
        ({"reference": 49.5}, "reference differs"),
        ({"value": float("nan")}, "nonfinite"),
    ],
)
def test_wrong_crossing_cannot_be_mislabeled(change, error):
    cases = pair()
    cases[0]["crossing"].update(change)
    CROSSINGS.mkdir(parents=True)
    (CROSSINGS / "anchor-current.html").write_text(block(cases))
    with pytest.raises(ValueError, match=error):
        catalog()


def test_shared_eye_pair_requires_new_export():
    cases = pair()
    cases[0]["assumptions"] = {"bridle": {"eye_below_center_m": 0.4}}
    CROSSINGS.mkdir(parents=True)
    (CROSSINGS / "anchor-current.html").write_text(block(cases))
    with pytest.raises(ValueError, match="separate buoy eyes"):
        catalog()


def test_duplicate_side_rejected():
    CROSSINGS.mkdir(parents=True)
    below = pair()[0]
    (CROSSINGS / "anchor-current.html").write_text(block([below, below]))
    with pytest.raises(ValueError, match="above and one below"):
        catalog()


@pytest.mark.parametrize("key", ["swan-d", "a?b"])
def test_ambiguous_or_unsafe_asset_paths_rejected(key):
    save(SOURCE / f"{key}.json", sample(key))
    save(IRREGULAR, sample("swan-d"))
    with pytest.raises(ValueError, match="Unsafe or duplicate"):
        render()
    assert not Path("reports/assets").exists()


def test_wrong_peak_seed_rejected():
    save(PEAKS / "b-29.json", dict(sample("swan-b"), seed=43))
    with pytest.raises(ValueError, match="seed"):
        catalog()


def test_template_tokens_must_be_unique():
    with Path("viewer.html").open("a") as page:
        page.write("__THREE_ASSEMBLY__")
    with pytest.raises(ValueError, match="__THREE_ASSEMBLY__"):
        render()
