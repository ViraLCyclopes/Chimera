import json
import subprocess
import sys

import numpy as np
import pytest
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation

from chimera import ROOT, free_folder, safe_name
from core.blender import run
from helpers import FIXTURE, open_edges

blender = pytest.mark.blender


def hausdorff(a, b):
    a, b = np.asarray(a), np.asarray(b)
    return max(cKDTree(a).query(b)[0].max(), cKDTree(b).query(a)[0].max())


@pytest.fixture(scope="module")
def export(tmp_path_factory):
    out = tmp_path_factory.mktemp("export")
    done = subprocess.run([sys.executable, str(ROOT / "chimera.py"), "preview", str(FIXTURE), "--out", str(out)],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert done.returncode == 0, done.stdout + done.stderr
    return out / "New hybrid"


@pytest.fixture(scope="module")
def dump(export, tmp_path_factory):
    out = tmp_path_factory.mktemp("dump") / "dump.json"
    run(str(ROOT / "tests/in_blender/dump_preview.py"), str(export / "New hybrid.blend"), str(export / "New hybrid.fbx"), str(out))
    return json.loads(out.read_text())


def test_world_matches_scipy(new_hybrid):
    s = new_hybrid.skeleton
    want = np.tile(np.eye(4), (len(s.names), 1, 1))
    want[:, :3, :3] = Rotation.from_quat(s.rest[:, :4]).as_matrix() * s.rest[:, None, 7:10]
    want[:, :3, 3] = s.rest[:, 4:7]
    for i, p in enumerate(s.parents):
        want[i] = want[p] @ want[i] if p >= 0 else want[i]
    np.testing.assert_allclose(s.world(), want, atol=1e-6)


@blender
def test_blend_has_the_preview_shape(dump, new_hybrid):
    want = np.concatenate([p.positions for p in new_hybrid.pieces])
    assert hausdorff(dump["blend"]["vertices"], want) < 1e-4          # metres
    assert dump["blend"]["triangles"] == sum(len(p.triangles) for p in new_hybrid.pieces)


@blender
def test_it_is_in_quads_that_change_nothing(dump, new_hybrid):
    """Every quad splits back into the two triangles it was made of, with their own UVs and normals."""
    for made in (dump["blend"], dump["fbx"]):
        assert 2 * made["quads"] > 0.7 * made["triangles"]
    assert dump["blend"]["quads"] == dump["fbx"]["quads"]
    assert dump["blend"]["quads_on_ring"] == 0               # the stitched joins stay as they were made
    assert dump["blend"]["marked_seams"] > 100

    def each(triangles):                                     # one row per triangle: 3 x (place, UV, normal), first corner fixed
        rows = triangles.reshape(-1, 3, 8)
        first = np.lexsort(rows[:, :, :5].round(4).transpose(2, 0, 1)[::-1], axis=1)[:, 0]
        return np.stack([rows[np.arange(len(rows)), (first + k) % 3] for k in range(3)], axis=1).reshape(-1, 24)

    want = each(np.concatenate([np.concatenate([p.positions, p.uvs * [1, -1] + [0, 1], p.normals], axis=1)[p.triangles].reshape(-1, 24)
                                for p in new_hybrid.pieces]))
    assert hausdorff(each(np.array(dump["blend"]["drawn"])), want) < 0.05       # places and UVs far closer; normals are stored in 16 bits


@blender
def test_fbx_comes_back_the_same(dump):
    assert hausdorff(dump["fbx"]["vertices"], dump["blend"]["vertices"]) < 1e-3
    assert dump["fbx"]["triangles"] == dump["blend"]["triangles"]
    fbx, blend = dump["fbx"]["heads_by_name"], dump["blend"]["heads_by_name"]
    assert fbx.keys() == blend.keys()
    assert max(np.linalg.norm(np.subtract(fbx[n], blend[n])) for n in blend) < 1e-3


@blender
def test_it_is_in_rest_pose_without_animation(dump):
    assert dump["blend"]["actions"] == [] and dump["fbx"]["actions"] == []
    assert dump["blend"]["posed_bones"] == 0


@blender
def test_bones_sit_where_they_were_joined(dump, new_hybrid):
    np.testing.assert_allclose(dump["blend"]["heads_by_index"], new_hybrid.skeleton.heads(), atol=1e-4)


@blender
def test_weights_are_those_of_the_hybrid(dump, new_hybrid):
    """Total weight on every bone, area aside, survives the trip into the .blend and the FBX."""
    want = np.zeros((len(new_hybrid.skeleton.names), 3))
    for p in new_hybrid.pieces:
        corner = p.triangles.ravel()
        for k in range(4):
            np.add.at(want, p.joints[corner, k], p.weights[corner, k, None] * p.positions[corner])
    np.testing.assert_allclose(dump["blend"]["weighted_corners_by_index"], want, atol=0.5)
    for name, value in dump["blend"]["weighted_corners_by_name"].items():
        np.testing.assert_allclose(dump["fbx"]["weighted_corners_by_name"].get(name, [0, 0, 0]), value, atol=0.5)


@blender
def test_one_welded_mesh_with_a_material_per_donor(dump, new_hybrid):
    assert dump["blend"]["meshes"] == 1
    assert dump["blend"]["skin_materials"] == 6
    skin = [p for p in new_hybrid.pieces if p.is_skin]
    raw, _, seam = open_edges(skin)            # the few the donors' own models have, see test_bundle
    assert dump["blend"]["open_edges_at_seams"] == int((seam[raw] > 0).all(1).sum())


@blender
def test_uvs_are_the_original_ones(dump, new_hybrid):
    want = np.concatenate([p.uvs for p in new_hybrid.pieces]) * [1, -1] + [0, 1]
    assert hausdorff(dump["blend"]["corner_uvs"], want) < 1e-5


@blender
def test_materials_use_the_original_diffuse(dump, export, new_hybrid):
    # the Dimetrodon also brings a second one, for its film skin, that no material should pick
    want = sorted(p.material.lower() + ".pbasediffusetexture.png" for p in new_hybrid.pieces if p.is_skin)
    assert len(want) == 6 and all(list((export / "textures").rglob(n)) for n in want)
    assert sorted(dump["blend"]["diffuse_files"]) == want
    assert sorted(dump["fbx"]["diffuse_files"]) == want
    assert dump["blend"]["missing_images"] == [] and dump["fbx"]["missing_images"] == []


@blender
def test_painted_colour_and_report_come_along(export):
    assert sorted(f.name for f in export.iterdir()) == ["New hybrid.blend", "New hybrid.fbx", "chimera.json", "report.txt", "textures"]
    assert len(list((export / "textures/painted").glob("*.png"))) == 6
    report = (export / "report.txt").read_text(encoding="utf-8")
    assert "Ankylodocus" in report and "Brachiosaurus" in report and "male" in report.lower()


@blender
def test_it_carries_what_combine_needs(export, dump, bent):
    about = json.loads((export / "chimera.json").read_text(encoding="utf-8"))
    assert about["kind"] == "preview" and about["blend"] == "New hybrid.blend" and len(about["sources"]) == 6
    for s in about["sources"]:
        assert (export / s["folder"] / f"{s['skin']}.pbasediffusetexture.png").is_file() and (export / s["painted"]).is_file()
    size = {s["label"]: s["size"] for s in about["sources"]}
    assert size["Ankylodocus"] == pytest.approx(1, abs=1e-3)                # the body is as large as in the game
    assert size["Dimetrodon Female"] > 3 and size["Albertosaurus Female"] < 0.8
    assert {s["label"]: s["radius"] for s in about["sources"]}["Dimetrodon Female"] == pytest.approx(1.9, abs=0.6)
    assert sorted(dump["blend"]["sources"]) == sorted(size)                 # every skin material says whose it is
    assert hausdorff(dump["blend"]["on_rig"], np.concatenate([p.positions for p in bent.pieces])) < 1e-4


@blender
def test_duplicate_bone_names_keep_their_weights(tmp_path):
    out = tmp_path / "toy.json"       # two bones, both named "a", one vertex on each
    run(str(ROOT / "tests/in_blender/toy_weights.py"), str(out))
    assert json.loads(out.read_text()) == {"0": [1.0, 0.0], "1": [0.0, 1.0], "2": [0.5, 0.5]}


def test_second_export_goes_beside_the_first(tmp_path):
    (tmp_path / "New hybrid").mkdir()
    assert free_folder(tmp_path / "New hybrid").name == "New hybrid (2)"
    (tmp_path / "New hybrid (2)").mkdir()
    assert free_folder(tmp_path / "New hybrid").name == "New hybrid (3)"


def test_names_windows_forbids_are_replaced():
    assert safe_name('T: "Rex"/2?') == "T_ _Rex__2_"
    assert safe_name("CON.") == "_CON"
