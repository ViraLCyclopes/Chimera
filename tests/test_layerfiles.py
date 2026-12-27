"""The game's own layer files for a combined hybrid. What one sees is worked out here from the shader's rules (copy in the
JWE3 Variant Editor, vendor/blender_layer_nodes.py), apart from the code under test."""
import xml.etree.ElementTree as ET

import numpy as np
import pytest

from core.layerfiles import Source, write
from core.layers import SLOTS, Choice, read
from PIL import Image

SETTINGS = {"pDiffuseContrast": "0.5", "pDiffuseSaturation": "1.0", "pGlobalColouringWeight": "1.0", "pHeightBlendScaleA": "0.02",
            "pHeightBlendScaleB": "0.08", "pHeightOffset": "0.07", "pHeightScale": "0.02", "pRemapLutIndex": "5", "pUVEnableProjection": "1",
            "pUVOffset": "0.5 0.5", "pUVRotationAngle": "0.49", "pUVRotationPosition": "0.0 0.0", "pUVTile": "18.0 21.0"}
WHOLE = ("pRemapLutIndex", "pUVEnableProjection", "pLayered_LayerCount", "pLayered_BlendWeightBatchCount", "pLayered_EnableWarp")


def fgm(path, shader, values, textures=()):
    slots = "".join(f'\t\t<textureinfo name="{n}" dtype="FgmDtype.{"TEXTURE" if d else "RGBA"}">\n\t\t\t<value>\n' + (
        f'\t\t\t\t<texindex array_index="0" />\n\t\t\t</value>\n\t\t\t<dependency_name>{d}</dependency_name>\n' if d else
        '\t\t\t\t<bytecolor r="127" g="127" b="0" a="0" />\n\t\t\t\t<bytecolor r="255" g="255" b="255" a="255" />\n\t\t\t</value>\n')
        + "\t\t</textureinfo>\n" for n, d in textures)
    path.write_text(f'<FgmHeader shader_name="{shader}" game="Jurassic World Evolution 3">\n' + (f"\t<textures>\n{slots}\t</textures>\n" if slots else "")
                    + "\t<attributes>\n" + "".join(
        f'\t\t<attribinfo name="{k}" dtype="FgmDtype.{"INT" if k in WHOLE else "FLOAT"}">\n\t\t\t<value>{v}</value>\n\t\t</attribinfo>\n' for k, v in values.items())
        + "\t</attributes>\n</FgmHeader>\n", encoding="utf-8")


def values(path):
    return {a.get("name"): [float(v) for v in a.findtext("value").split()] for a in ET.parse(path).getroot().iter("attribinfo")}


def dinosaur(folder, name, layers, height="1.0", count=16, warp=1, skins=()):
    """layers: per number, None for an empty place, else (swatch, settings that differ)."""
    folder.mkdir(parents=True)
    low, rows = name.lower(), []
    for i, layer in enumerate(layers, 1):
        if layer is None:
            rows.append('\t\t<layer increment_channel="0" />\n')
            continue
        fgm(folder / f"{low}_layer_{i:02d}.fgm", "DinosaurLayered_Layer", {**SETTINGS, **layer[1]})
        rows.append(f'\t\t<layer increment_channel="1">\n\t\t\t<texture_fgm_name>{layer[0]}</texture_fgm_name>\n'
                    f'\t\t\t<transform_fgm_name>{name}_Layer_{i:02d}</transform_fgm_name>\n\t\t</layer>\n')
    (folder / f"{low}_layers.dinosaurmateriallayers").write_text(
        f'<DinoLayersHeader layer_count="{len(layers)}" zero="0" game="Jurassic World Evolution 3">\n\t<fgm_name>123::{name}_Layers</fgm_name>\n'
        f'\t<layers pool_type="4">\n{"".join(rows)}\t</layers>\n</DinoLayersHeader>\n', encoding="utf-8")
    fgm(folder / f"{low}.fgm", "DinosaurLayered_Layered_Opaque", {"pLayered_BlendWeightBatchCount": 4, "pLayered_EnableWarp": warp, "pLayered_HeightScale": height,
        "pLayered_LayerCount": count, "pNormalContrast": "0.0"},
        [("pLayered_BlendWeights", f"{low}.playered_blendweights.tex"), ("pLayered_WarpOffset", f"{low}.playered_warpoffset.tex" if warp else None)])
    for piece in range(4):
        for letter in "RGBA":
            Image.new("L", (4, 4), 255).save(folder / f"{low}.playered_blendweights_[{piece:02d}]_{letter}.png")
    for skin, on in skins:
        fgm(folder / f"{low}_variant_{skin}.fgm", "DinosaurLayered_Variant", {"u_globalPaletteSeed": 7, **{
            f"{k}{n}": v for n in range(1, 17) for k, v in (("u_enableRemapIndex", int(n in on)), ("u_enableGlobalColourWeight", int(n in on)), ("u_remapIndex", 3))}})
    return folder


REX = [("Swatch_Thero_TRex_LumpySkin", {}), ("Swatch_Bone", {}), None, ("Swatch_Nail", {})]
SPINO = [("Swatch_Thero_Spino_LongScales", {}), ("Swatch_Thero_Spino_RoundVaried", {"pUVEnableProjection": "0", "pUVTile": "7.0 6.0"})]
# radius of its own model, times its own size on the hybrid, metres per step in its old UVs there, size of its islands in the new map
SIZES = {"Rex": (6.0, 1.0, 9.0, 0.8), "Spino": (8.0, 0.5, 5.0, 0.6)}
HALF = 7.5


@pytest.fixture
def two(tmp_path):
    dinosaur(tmp_path / "Rex", "Rex", REX, height="0.8", count=3, warp=0, skins=[("01_00", range(1, 17)), ("01_01", [1, 2]), ("01_02", [])])
    dinosaur(tmp_path / "Spino", "Spino", SPINO, height="1.2")
    return sources(tmp_path)


def sources(folder):
    out = []
    for name, (radius, size, metres, scale) in SIZES.items():
        body = read(folder / name, name.lower(), radius, size, metres, metres / scale)
        out.append(Source(name, folder / name, name.lower(), body, radius * size, scale))
    return out


def chosen(*slots, goes=None):
    return Choice(list(slots) + [None] * (SLOTS - len(slots)), goes, 1.0, None)


def looks(v, height, radius, metres_per_uv):
    """What one sees of a layer on a model with this half length: repeats in metres, slope, and heights in metres."""
    tile = np.array(v["pUVTile"])
    amplitude = v["pHeightScale"][0] / tile.max() * height                  # _osl_height_params
    offset = v["pHeightOffset"][0] * 0.01 * height
    metres = radius if v["pUVEnableProjection"][0] else metres_per_uv
    slope = amplitude * tile / metres * radius                              # gradient per metre, times half the model's length
    blend = [v[k][0] * amplitude * 2e4 for k in ("pHeightBlendScaleA", "pHeightBlendScaleB")]
    return np.concatenate([metres / tile, slope, [amplitude * radius, offset * radius], blend])


def test_a_layer_looks_the_same_on_the_hybrid(two, tmp_path):
    write(tmp_path / "out", two, chosen((0, 0), (1, 0), (1, 1), (0, 2)), HALF, set())
    for slot, name, number in ((1, "Rex", 1), (2, "Spino", 1), (3, "Spino", 2), (4, "Rex", 4)):
        radius, size, metres, scale = SIZES[name]
        before = looks(values(tmp_path / name / f"{name.lower()}_layer_{number:02d}.fgm"), {"Rex": 0.8, "Spino": 1.2}[name], radius * size, metres)
        after = looks(values(tmp_path / f"out/rex_layer_{slot:02d}.fgm"), 0.8, HALF, metres / scale)
        np.testing.assert_allclose(after, before, rtol=1e-3, err_msg=f"{name} {number}")


def test_everything_else_in_a_layer_stays(two, tmp_path):
    write(tmp_path / "out", two, chosen((0, 0), (1, 1)), HALF, set())
    was, now = values(tmp_path / "Spino/spino_layer_02.fgm"), values(tmp_path / "out/rex_layer_02.fgm")
    changed = {k for k in was if was[k] != now[k]}
    assert was.keys() == now.keys() and changed == {"pUVTile", "pHeightScale", "pHeightOffset", "pHeightBlendScaleA", "pHeightBlendScaleB"}
    text = (tmp_path / "out/rex_layer_02.fgm").read_text(encoding="utf-8")
    assert "<value>5</value>" in text and text.startswith('<FgmHeader shader_name="DinosaurLayered_Layer" game="Jurassic World Evolution 3">')


def test_the_list_names_sixteen_in_order(two, tmp_path):
    write(tmp_path / "out", two, chosen((0, 0), (0, 1), (1, 0), None, (1, 1)), HALF, set())
    root = ET.parse(tmp_path / "out/rex_layers.dinosaurmateriallayers").getroot()
    rows = [(n.get("increment_channel"), n.findtext("texture_fgm_name"), n.findtext("transform_fgm_name")) for n in root.iter("layer")]
    assert root.get("layer_count") == "16" and root.findtext("fgm_name") == "123::Rex_Layers" and root.find("layers").get("pool_type") == "4"
    assert rows[:5] == [("1", "Swatch_Thero_TRex_LumpySkin", "Rex_Layer_01"), ("1", "Swatch_Bone", "Rex_Layer_02"),
                        ("1", "Swatch_Thero_Spino_LongScales", "Rex_Layer_03"), ("1", None, "Rex_Layer_04"),
                        ("1", "Swatch_Thero_Spino_RoundVaried", "Rex_Layer_05")]
    assert all(r == ("1", None, f"Rex_Layer_{i:02d}") for i, r in enumerate(rows, 1) if i > 5) and len(rows) == 16
    assert {f.name for f in (tmp_path / "out").glob("*_layer_*.fgm")} == {f"rex_layer_{i:02d}.fgm" for i in range(1, 17)}


def test_one_settings_file_used_twice_becomes_two(two, tmp_path):
    path = tmp_path / "Rex/rex_layers.dinosaurmateriallayers"
    path.write_text(path.read_text(encoding="utf-8").replace("Rex_Layer_02", "Rex_Layer_01"), encoding="utf-8")
    write(tmp_path / "out", sources(tmp_path), chosen((0, 0), (1, 0)), HALF, set())
    names = [n.text for n in ET.parse(tmp_path / "out/rex_layers.dinosaurmateriallayers").getroot().iter("transform_fgm_name")]
    assert len(set(names)) == 16


def test_the_body_material_gets_room_for_all_layers(two, tmp_path):
    write(tmp_path / "out", two, chosen((0, 0), (1, 0)), HALF, {"playered_blendweights", "playered_warpoffset"})
    now = values(tmp_path / "out/rex.fgm")
    assert now["pLayered_LayerCount"] == [16] and now["pLayered_BlendWeightBatchCount"] == [4] and now["pLayered_EnableWarp"] == [1]
    assert now["pLayered_HeightScale"] == [0.8]
    warp = next(t for t in ET.parse(tmp_path / "out/rex.fgm").getroot().iter("textureinfo") if t.get("name") == "pLayered_WarpOffset")
    assert warp.get("dtype") == "FgmDtype.TEXTURE" and warp.findtext("dependency_name") == "rex.playered_warpoffset.tex"
    assert [c.tag for c in warp.find("value")] == ["texindex"]


def test_a_body_material_that_fits_is_not_written(two, tmp_path):
    write(tmp_path / "out", two[::-1], chosen((0, 0), (1, 0)), HALF, {"playered_blendweights", "playered_warpoffset"})
    assert not (tmp_path / "out/spino.fgm").exists() and (tmp_path / "out/spino_layer_02.fgm").exists()


def test_skins_let_the_others_layers_have_their_own_colours(two, tmp_path):
    write(tmp_path / "out", two, chosen((0, 0), (1, 0), (0, 2), (1, 1)), HALF, set())
    assert {f.name for f in (tmp_path / "out/skins").iterdir()} == {"rex_variant_01_00.fgm", "rex_variant_01_01.fgm"}
    was, now = (values(tmp_path / p / "rex_variant_01_00.fgm") for p in ("Rex", "out/skins"))
    assert {k for k in was if was[k] != now[k]} == {f"u_enable{k}{n}" for k in ("RemapIndex", "GlobalColourWeight") for n in (2, 4)}
    assert now["u_enableRemapIndex2"] == [0] and now["u_enableRemapIndex3"] == [1]


def test_the_notes_say_what_to_do_with_them(two, tmp_path):
    notes = "\n".join(write(tmp_path / "out", two, chosen((0, 0), (1, 0), (1, 1)), HALF, set()))
    assert "15.00 m" in notes and "rex.fgm" in notes and "2 skins" in notes
    assert "Not in the body's own archive yet" in notes and "rex_layer_03.fgm" in notes and "rex_layer_02.fgm" not in notes


def test_a_body_without_layers_gets_none(tmp_path):
    (tmp_path / "Rex").mkdir()
    dinosaur(tmp_path / "Spino", "Spino", SPINO)
    notes = write(tmp_path / "out", sources(tmp_path), chosen((1, 0)), HALF, set())
    assert not (tmp_path / "out").exists() and "no layer files" in notes[0]
