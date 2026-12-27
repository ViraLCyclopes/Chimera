"""A hybrid with feathers and its pattern off, exported and combined."""
import json
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from core.combine import plain_level
from exports import blends, dump, make, picture, skin
from helpers import P, edited_hybrid

pytestmark = pytest.mark.blender


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    return make(tmp_path_factory.mktemp("made"), edited_hybrid(
        tmp_path_factory.mktemp("feathered"), body=P + "atrociraptor/male/atrociraptor_male", pattern=False,
        parts={"arms": {"modelId": P + "deinocheirus/female/deinocheirus_female", "name": "Deinocheirus"}}))


@pytest.fixture(scope="module")
def dumps(made, tmp_path_factory):
    fbx = {("fbx", when): next(folder.glob("*.fbx")) for when, folder in zip(("before", "after"), made["preview"])}
    return dump({**blends(made), **fbx}, tmp_path_factory.mktemp("dumps"))


def test_a_pattern_that_is_off_is_off_in_the_game_too(made):
    """Every pattern map of the body has to be plain, at the level that is plain on that one."""
    export, out = made["preview"]
    body = json.loads((export / "chimera.json").read_text(encoding="utf-8"))["sources"][0]
    own = {f.name: picture(f)[..., 0] for f in (export / body["folder"]).glob("*patternset_*.u_basepatternmap.png")}
    assert any(np.ptp(p) for p in own.values())
    for name, before in own.items():
        after = picture(out / "textures" / name)[..., 0]
        assert after.shape == before.shape and (after == plain_level(before)).all(), name
    report = (out / "report.txt").read_text(encoding="utf-8")
    assert "The pattern is off" in report and "u_basepatternmap" not in report


@pytest.mark.parametrize("kind", ["preview", "rig"])
def test_feathers_stay_a_piece_of_their_own(made, dumps, kind):
    export, out = made[kind]
    name = "Deinocheirus_Feathers"
    used = {}
    for when, folder in (("before", export), ("after", out)):
        about, _ = dumps[kind, when]
        mesh = next(m for m in about["meshes"].values() if any(m["sources"]))
        i = mesh["materials"].index(name)
        assert mesh["sources"][i] is None and mesh["cut_out"][i] and about["missing"] == []
        assert [mesh["cut_out"][k] for k, s in enumerate(mesh["sources"]) if s] == [False] * sum(map(bool, mesh["sources"]))
        used[when] = {k: Path(v) for k, v in mesh["images"][i].items()}
        assert set(used[when]) == {"Diffuse", "Cards", "Hybrid colour"}
        assert all(folder in p.parents for p in used[when].values())
        assert np.array(Image.open(used[when]["Cards"]))[..., 3].min() == 0
    # Combining gives the skin the hybrid's colours, and the feathers with it.
    assert used["before"]["Diffuse"].name != used["before"]["Hybrid colour"].name
    assert used["after"]["Diffuse"].name == used["after"]["Hybrid colour"].name
    old, was, _ = skin(dumps[kind, "before"])
    new, label, _ = skin(dumps[kind, "after"])
    f = label == name
    assert f.sum() > 100 and np.array_equal(f, was == name)
    assert np.array_equal(old["uv"][f], new["uv"][f]) and np.array_equal(old["cards"][f], new["cards"][f])
    assert np.ptp(new["cards"][f], axis=(0, 1)).min() > 0.05
    if kind == "rig":
        assert np.ptp(new["cards"][~f], axis=(0, 1)).max() < 1e-6            # what the body's own skin has there
    assert len(set(label)) == 2 and name in (out / "report.txt").read_text(encoding="utf-8")


def test_an_fbx_has_feathers_as_whole_cards(dumps):
    """It can't say that a picture belongs on the second UV map, and has no mixing. So it gets the colour alone, not a cut in the wrong places."""
    for when, colour in (("before", "colour.png"), ("after", "in the hybrid's colour.png")):
        about, arrays = dumps["fbx", when]
        (name, mesh), = about["meshes"].items()
        i = mesh["materials"].index("Deinocheirus_Feathers")
        assert mesh["colour"][i].endswith(colour) and not mesh["cut_out"][i]
        assert all(mesh["colour"]) and mesh["uv_maps"] == 2 and about["missing"] == []
