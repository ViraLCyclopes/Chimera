import json
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET

import numpy as np
import pytest
from PIL import Image

from chimera import ROOT
from core.blender import run
from core import places
from core.combine import CombineError, Skin, combine, plain_level
from exports import blends, chimera, contents, dump, make, picture, skin
from helpers import FIXTURE
from test_atlas import read
from test_layerfiles import values

pytestmark = pytest.mark.blender
SKIN = "ankylodocus"


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    return make(tmp_path_factory.mktemp("made"), FIXTURE, edited=True)


@pytest.fixture(scope="module")
def dumps(made, tmp_path_factory):
    return dump(blends(made), tmp_path_factory.mktemp("dumps"))


def test_one_skin_material_inside_one_square(dumps):
    for name in ("preview", "rig"):
        about, _ = dumps[name, "after"]
        new, label, names = skin(dumps[name, "after"])
        assert set(label) == {"New hybrid"} and len(names) == 1
        assert about["meshes"][names[0]]["materials"] == ["New hybrid"] and about["meshes"][names[0]]["uv_maps"] == {"preview": 1, "rig": 2}[name]      # the game has a second
        assert new["uv"].min() >= 0 and new["uv"].max() <= 1
        assert about["missing"] == []


def test_both_versions_get_the_same_map_and_textures(made, dumps):
    a, b = (contents(made[n][1] / "textures") for n in ("preview", "rig"))
    assert a == b and len(a) >= 24
    assert (made["preview"][1] / "layers.json").read_text() == (made["rig"][1] / "layers.json").read_text()
    rows = []
    for n in ("preview", "rig"):
        new, *_ = skin(dumps[n, "after"])
        rows.append(np.concatenate([new["on_rig"], new["uv"]], 2).reshape(-1, 5))
    order = [np.lexsort(r[:, :3].round(3).T) for r in rows]
    from scipy.spatial import cKDTree
    assert cKDTree(rows[0]).query(rows[1])[0].max() < 1e-4 and len(order[0]) == len(order[1])


def test_only_uvs_and_materials_change(dumps):
    for name in ("preview", "rig"):
        (_, before), (_, after) = dumps[name, "before"], dumps[name, "after"]
        assert {k for k in after if k not in before} <= {"New hybrid|cards"} and before.keys() <= after.keys()       # the second map
        for k in before:
            if not k.endswith(("|uv", "|slot")):
                assert np.array_equal(before[k], after[k]), k


def test_every_part_keeps_its_look(made, dumps):
    export, out = made["preview"]
    about = json.loads((export / "chimera.json").read_text(encoding="utf-8"))
    (old, label, _), (new, _, _) = skin(dumps["preview", "before"]), skin(dumps["preview", "after"])
    away = (old["seam"] == 0).all((1, 2))
    lined = np.linalg.norm(np.ptp(new["uv"], axis=1), axis=1) * 2048 > 6       # large enough to have a middle of its own
    seen = 0
    for s in about["sources"]:
        mine = away & lined & (label == s["label"])
        spots = old["uv"][mine].mean(1), new["uv"][mine].mean(1)
        folder, was = export / s["folder"], f"{s['skin']}."
        pairs = [(export / s["painted"], "pbasediffusetexture.png", 3), (folder / f"{was}pbasediffusetexture.png", "original colours/", 3),
                 (folder / f"{was}pbasenormaltexture_A.png", "pbasenormaltexture_A.png", 1),
                 (folder / f"{was}pbaseaotexture_R.png", "pbaseaotexture_R.png", 1)]
        for a, b, channels in pairs:
            b = out / "textures" / (f"{b}{SKIN}.pbasediffusetexture.png" if b.endswith("/") else f"{SKIN}.{b}")
            gap = np.abs(read(picture(a)[..., :channels], spots[0]) - read(picture(b)[..., :channels], spots[1])).max(1)
            # the grain in a roughness map is as fine as its pixels, so reading between them is not exact
            assert np.median(gap) < 4 and np.percentile(gap, 95) < 12, (s["label"], b.name, np.percentile(gap, [50, 95]))
            seen += len(gap)
    assert seen > 20000


def test_layers_land_where_the_list_says(made, dumps):
    export, out = made["preview"]
    about = json.loads((export / "chimera.json").read_text(encoding="utf-8"))
    list_ = json.loads((out / "layers.json").read_text(encoding="utf-8"))
    (old, label, _), (new, _, _) = skin(dumps["preview", "before"]), skin(dumps["preview", "after"])
    away = (old["seam"] == 0).all((1, 2))
    checked = 0
    for slot in list_["slots"]:
        if slot is None:
            continue
        joined = [slot] + slot["also"]
        for one in joined:
            if sum(o["from"] == one["from"] for o in joined) > 1:
                continue                                        # two of the same dinosaur's layers share this mask
            s = next(s for s in about["sources"] if s["label"] == one["from"])
            mine = away & (label == s["label"])
            c, n = one["channel"], slot["slot"] - 1
            a = picture(export / s["folder"] / f"{s['skin']}.playered_blendweights_[{c // 4:02d}]_{'RGBA'[c % 4]}.png")
            b = picture(out / "textures" / f"{SKIN}.playered_blendweights_[{n // 4:02d}]_{'RGBA'[n % 4]}.png")
            gap = np.abs(read(a, old["uv"][mine].mean(1)) - read(b, new["uv"][mine].mean(1)))
            assert np.median(gap) < 2 and np.percentile(gap, 95) < 25, (one["from"], one["layer"], np.percentile(gap, [50, 95]))
            checked += 1
    assert checked > 16


def test_the_list_accounts_for_every_layer(made):
    out = made["rig"][1]
    list_ = json.loads((out / "layers.json").read_text(encoding="utf-8"))
    report = (out / "report.txt").read_text(encoding="utf-8")
    assert len(list_["slots"]) == 16 and 0.7 < list_["exact"] <= 1
    named = [(o["from"], o["layer"]) for s in list_["slots"] if s for o in [s] + s["also"]] + [(o["from"], o["layer"]) for o in list_["dropped"] + list_["unused"]]
    about = json.loads((made["rig"][0] / "chimera.json").read_text(encoding="utf-8"))
    real = 0
    for s in about["sources"]:
        lists = list((made["rig"][0] / s["folder"]).glob("*layers.dinosaurmateriallayers"))
        assert len(lists) == 1
        real += sum((n.text or "").strip().lower().startswith("swatch") for n in ET.parse(lists[0]).getroot().iter("texture_fgm_name"))
    assert len(named) == len(set(named)) == real > 80
    for s in list_["slots"]:
        if s and s["from"] == "Ankylodocus":
            assert s["slot"] == s["layer"]                      # the body's skins count on these numbers
    for o in [a for s in list_["slots"] if s for a in s["also"]] + list_["dropped"]:
        assert f"{o['from']} {o['layer']}" in report


def test_the_small_head_is_not_given_up_for_the_large_tail(made):
    """It has 2% of the skin, but three times as much of the texture, and it is where people look. Weighed by skin alone it ends at 0.22."""
    list_ = json.loads((made["rig"][1] / "layers.json").read_text(encoding="utf-8"))
    every = [(s, 0) for s in list_["slots"] if s] + [(o, o["unlike"]) for s in list_["slots"] if s for o in s["also"]] + [(o, 1) for o in list_["dropped"]]
    head = [(o["share"], unlike) for o, unlike in every if o["from"] == "Albertosaurus Female"]
    assert sum(a * b for a, b in head) / sum(a for a, _ in head) < 0.215


def test_plain_skin_stays_plain_on_every_part(made, dumps):
    """The pattern map holds levels, and the Dimetrodon's plain one is not the body's."""
    export, out = made["preview"]
    about = json.loads((export / "chimera.json").read_text(encoding="utf-8"))
    (old, label, _), (new, _, _) = skin(dumps["preview", "before"]), skin(dumps["preview", "after"])
    name = f"{SKIN}_patternset_01.u_basepatternmap.png"
    combined = picture(out / "textures" / name)[..., :1]
    for s in about["sources"]:
        mine = (old["seam"] == 0).all((1, 2)) & (label == s["label"])
        own = picture(next((export / s["folder"]).glob("*patternset_01.u_basepatternmap.png")))[..., :1]
        was, now = read(own, old["uv"][mine].mean(1))[:, 0], read(combined, new["uv"][mine].mean(1))[:, 0]
        assert np.median(np.abs((was - plain_level(own)) - (now - 137.5))) < 2, s["label"]


def test_hand_edits_are_kept(made, dumps):
    (_, before), (about, after) = dumps["edited", "before"], dumps["edited", "after"]
    assert before.keys() == after.keys()
    new, label, names = skin(dumps["edited", "after"])
    assert len(names) == 2 and set(label) == {"New hybrid", "Horn"}     # the split-off part is still its own object
    for k in before:
        if not k.endswith(("|uv", "|slot")):
            assert np.array_equal(before[k], after[k]), k
    old, was, _ = skin(dumps["edited", "before"])
    assert (label == "Horn").sum() == (was == "Horn").sum() > 0
    assert np.array_equal(old["uv"][was == "Horn"], new["uv"][label == "Horn"])
    assert "Horn" in (made["edited"][1] / "report.txt").read_text(encoding="utf-8")


def test_a_missing_texture_is_named(tmp_path):
    source = {"label": "Rex", "model_id": "a/rex", "folder": "textures/Rex", "skin": "rex", "painted": "textures/painted/Rex.png", "radius": 1, "size": 1}
    place = np.array([[[0, 0, 0], [1, 0, 0], [0, 1, 0.0]]])
    one = Skin(np.array([[[0, 0], [1, 0], [0, 1.0]]]), place, np.zeros((1, 3)), np.zeros(1, int), place, 0.5)
    (tmp_path / "textures/Rex").mkdir(parents=True)
    with pytest.raises(CombineError, match="rex.pbasediffusetexture.png"):
        combine(tmp_path, {"sources": [source]}, one, tmp_path / "new")
    Image.new("RGB", (8, 8)).save(tmp_path / "textures/Rex/rex.pbasediffusetexture.png")
    with pytest.raises(CombineError, match="Rex.png"):
        combine(tmp_path, {"sources": [source]}, one, tmp_path / "new")
    assert not (tmp_path / "new").exists()


def test_what_is_in_the_folder(made):
    names = {n: {f.name for f in made[n][1].iterdir()} for n in ("preview", "rig")}
    both = {"textures", "layer files", "layers.json", "report.txt", "chimera.json", "uv_map.png", "compare_colour.png"}
    assert names["preview"] == both | {"New hybrid combined.blend", "New hybrid combined.fbx"}
    assert names["rig"] == both | {"New hybrid rig combined.blend"}


@pytest.mark.parametrize("version", ["preview", "rig"])
def test_the_games_own_reader_takes_the_layer_files(made, tmp_path, version):
    """Packed into an archive of their own, without textures, and taken out again with cobra-tools."""
    files, out = made[version][1] / "layer files", tmp_path / "out"
    flat = tmp_path / "flat"
    flat.mkdir()
    for f in files.rglob("*.*"):
        if f.is_file():
            shutil.copy2(f, flat)
    cobra = lambda *a: subprocess.run([sys.executable, "ovl_tool_cmd.py", *map(str, a), "-g", "Jurassic World Evolution 3"], cwd=places.cobra(),
                                      capture_output=True, text=True, encoding="utf-8", errors="replace")
    done = [cobra("new", "-i", flat, "-o", tmp_path / "test.ovl"), cobra("extract", tmp_path / "test.ovl", "-o", out)]
    assert not [x for d in done for x in (d.stdout + d.stderr).splitlines() if x.startswith(("ERROR", "CRITICAL"))]
    names = {f.name for f in flat.iterdir()}
    assert len(names) > 17 and names == {f.name for f in out.iterdir()}
    for name in names:
        a, b = (ET.parse(folder / name).getroot() for folder in (flat, out))
        texts = [[(n.tag, tuple(sorted(n.attrib.items())), (n.text or "").strip()) for n in r.iter()
                  if n.tag != "textures" or len(n)] for r in (a, b)]              # it writes an empty one for the game's own files too
        assert len(texts[0]) == len(texts[1])
        for (tag, attributes, x), (*_, y) in zip(*texts):
            assert x == y or np.allclose([float(v) for v in x.split()], [float(v) for v in y.split()], rtol=1e-5), (name, tag, x, y)


def test_the_rig_version_exports_with_cobra_tools(made, dumps, tmp_path):
    """Put in the place of the body's own mesh, it becomes an .ms2, and reads back as the same model."""
    blend, ms2 = next(made["rig"][1].glob("*.blend")), tmp_path / "models.ms2"
    assert "EXPORTED {'FINISHED'}" in run(str(ROOT / "tests/in_blender/to_game.py"), str(blend), SKIN, str(ms2))
    done = subprocess.run([sys.executable, str(ROOT / "tests/read_ms2.py"), str(ms2), SKIN, str(tmp_path / "back.npz")], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr[-2000:]
    shown = skin(dumps["rig", "after"])[0]
    with np.load(tmp_path / "back.npz") as back:
        assert str(back["material"]) == SKIN
        assert np.ptp(back["uv1"], 0).max() < 1e-3                       # as the game's own: one spot, outside the map
        assert np.allclose(back["uv1"][0], (-15.999, -15.999), atol=0.01)
        assert np.allclose(back["weights"].sum(1), 1, atol=0.01)
        from scipy.spatial import cKDTree
        away, nearest = cKDTree(back["positions"]).query(shown["co"].reshape(-1, 3))
        assert np.quantile(away, 0.999) < 0.005
        # cobra-tools cuts the quads its own way, and drops a triangle that lies right on another
        surface = lambda corners: np.linalg.norm(np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0]), axis=1).sum() / 2
        assert 0 <= len(shown["co"]) - len(back["triangles"]) <= 3
        assert surface(back["positions"][back["triangles"]]) == pytest.approx(surface(shown["co"]), rel=1e-3)


@pytest.mark.parametrize("version", ["preview", "rig"])
def test_the_layer_files_match_the_masks(made, version):
    out = made[version][1]
    list_ = json.loads((out / "layers.json").read_text(encoding="utf-8"))
    rows = list(ET.parse(next((out / "layer files").glob("*.dinosaurmateriallayers"))).getroot().iter("layer"))
    assert len(rows) == 16
    for slot, row in zip(list_["slots"], rows):
        assert row.get("increment_channel") == "1"
        assert (row.findtext("texture_fgm_name") or "").lower() == (slot["swatch"] if slot else "")


def test_a_part_has_as_many_scales_in_both_versions(made, dumps):
    """The parts are not equally large in them, and the game measures what is put on from the sides against the whole model."""
    slots = [s for s in json.loads((made["rig"][1] / "layers.json").read_text(encoding="utf-8"))["slots"] if s]
    tiles, across = {"preview": [], "rig": []}, {"preview": [], "rig": []}
    for version in tiles:
        shown, label, _ = skin(dumps[version, "before"])
        whole = np.ptp(shown["co"].reshape(-1, 3), axis=0).max() / 2
        for slot in slots:
            settings = values(next((made[version][1] / "layer files").glob(f"*_layer_{slot['slot']:02d}.fgm")))
            part = shown["co"][(label == slot["from"]) & (shown["seam"] == 0).all((1, 2))]
            length = np.sqrt(np.linalg.norm(np.cross(part[:, 1] - part[:, 0], part[:, 2] - part[:, 0]), axis=1).sum())
            tiles[version].append(settings["pUVTile"][0])
            across[version].append(settings["pUVTile"][0] * (length / whole if settings["pUVEnableProjection"][0] else 1))
    np.testing.assert_allclose(across["preview"], across["rig"], rtol=2e-3)
    assert not np.allclose(tiles["preview"], tiles["rig"], rtol=0.02)               # else this proves nothing


def test_what_it_refuses(made, tmp_path):
    old = tmp_path / "old export"
    old.mkdir()
    done = chimera("combine", old)
    assert done.returncode == 1 and "Export the hybrid again first" in done.stderr and "Traceback" not in done.stderr
    done = chimera("combine", made["rig"][1])
    assert done.returncode == 1 and "already combined" in done.stderr
    assert [f.name for f in tmp_path.iterdir()] == ["old export"]
    assert not made["rig"][1].with_name(made["rig"][1].name + " combined").exists()
