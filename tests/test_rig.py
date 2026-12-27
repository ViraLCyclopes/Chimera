import json
import subprocess
import sys

import numpy as np
import pytest
from PIL import Image
from scipy.spatial import cKDTree

from chimera import ROOT
from core.blender import run
from helpers import FIXTURE, open_edges, points_of

pytestmark = pytest.mark.blender


@pytest.fixture(scope="module")
def export(tmp_path_factory):
    out = tmp_path_factory.mktemp("rig")
    done = subprocess.run([sys.executable, str(ROOT / "chimera.py"), "rig", str(FIXTURE), "--out", str(out)],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert done.returncode == 0, done.stdout + done.stderr
    return out / "New hybrid on Ankylodocus rig"


@pytest.fixture(scope="module")
def rig_dump(export, tmp_path_factory):
    out = tmp_path_factory.mktemp("dump") / "rig.json"
    run(str(ROOT / "tests/in_blender/dump_rig.py"), str(export / "New hybrid rig.blend"), str(out))
    return json.loads(out.read_text())


def test_rig_is_the_bases_own(rig_dump, new_hybrid):
    assert rig_dump["bones_in_order"] == new_hybrid.base_skeleton.names
    np.testing.assert_allclose(rig_dump["heads_by_index"], new_hybrid.base_skeleton.heads(), atol=1e-4)


def test_bases_own_mesh_lies_where_the_import_has_it(rig_dump, thick):
    """The game's mesh and the imported copy of it agree, so the two coordinate systems do."""
    assert np.quantile(cKDTree(points_of(thick.base_pieces)).query(np.array(rig_dump["base_vertices"]))[0], 0.99) < 2e-3


def test_hybrid_is_bound_to_it(rig_dump, bent):
    assert rig_dump["hybrid"]["armature"] == rig_dump["base_armature"]
    assert rig_dump["hybrid"]["groups_without_bone"] == []
    assert rig_dump["hybrid"]["most_weights_per_vertex"] <= 4
    assert cKDTree(points_of(bent.pieces)).query(np.array(rig_dump["hybrid"]["vertices"]))[0].max() < 1e-4


def test_posing_does_not_tear(rig_dump, bent):
    # jaw open 25 degrees, knees and elbows 30, shoulder blades 10, neck and tail 10 per joint
    raw, _, seam = open_edges([p for p in bent.pieces if p.is_skin])     # the donors' own few, see test_bundle
    assert rig_dump["posed"]["open_edges_at_seams"] == int((seam[raw] > 0).all(1).sum())
    assert rig_dump["posed"]["moved"] > 1                                # the pose did something, in metres
    assert rig_dump["posed"]["growth_at_joins"] < 3.0
    assert rig_dump["posed"]["growth_elsewhere"] <= max(rig_dump["posed"]["growth_of_base"], 3.0)


def test_it_has_every_dinosaurs_own_textures(export, rig_dump, bent):
    about = json.loads((export / "chimera.json").read_text(encoding="utf-8"))
    assert about["kind"] == "rig" and about["blend"] == "New hybrid rig.blend"
    assert sorted(rig_dump["hybrid"]["sources"]) == sorted(s["label"] for s in about["sources"])
    assert len(rig_dump["hybrid"]["diffuse_files"]) == 6 and rig_dump["missing_images"] == []
    assert cKDTree(points_of(bent.pieces)).query(np.array(rig_dump["hybrid"]["on_rig"]))[0].max() < 1e-4


def test_pictures_and_report_are_there(export, thick):
    assert sorted(f.name for f in export.iterdir()) == [
        "New hybrid rig.blend", "chimera.json", "compare_front.png", "compare_quarter.png", "compare_side.png", "pose_test.png",
        "report.txt", "textures"]
    for f in export.glob("*.png"):
        assert np.asarray(Image.open(f).convert("L")).std() > 5          # not a blank picture
    report = (export / "report.txt").read_text(encoding="utf-8")
    assert "Head" in report and "Neck" in report and "lipLwr4" in report
