"""read_animations.py: a dinosaur's clips come out of the game complete, with the joints they move."""
import json
import struct
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pytest

from core import places
from core.gamefiles import extract
from helpers import ROOT

FEMALE = "content0/dinosaurs/land/triceratops/female/triceratops_female"
MALE = "content0/dinosaurs/land/triceratops/male/triceratops_male"
WITHOUT = "mdmegaraptor/dinosaurs/land/megadootor/female/megadootor_female"           # a mod's
APART = "chaoseffectultimsaurus/dinosaurs/land/ultimasaurusce/female/ultimasaurusce"            # a mod's


def read(model_id, out):
    return subprocess.run([sys.executable, "-I", str(ROOT / "read_animations.py"), model_id, str(out)], capture_output=True, text=True, encoding="utf-8")


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    """What was said about each, and its folder."""
    folder = tmp_path_factory.mktemp("animations")
    with ThreadPoolExecutor(3) as pool:
        bodies = [m for m in (FEMALE, MALE, WITHOUT, APART) if (places.game_data() / m).with_suffix(".ovl").is_file()]
        done = pool.map(lambda m: read(m, folder / m.rpartition("/")[2]), bodies)
        return {m: (said, folder / m.rpartition("/")[2]) for m, said in zip(bodies, done)}


@pytest.fixture(scope="module")
def clips(made):
    said, folder = made[FEMALE]
    assert said.returncode == 0, said.stderr
    return json.loads((folder / "clips.json").read_text(encoding="utf-8")), (folder / "clips.bin").read_bytes()


def decode(file, out):
    out.mkdir()
    subprocess.run([str(places.cobra() / "bin" / "jwe3_acl_decode.exe"), str(file), str(out / "clip")], check=True, capture_output=True)
    found = sorted(out.iterdir(), key=lambda f: int(f.suffixes[-2][1:]))
    return [f.read_bytes() for f in found]


def test_a_clip_taken_out_of_its_file_moves_exactly_as_in_it(clips, tmp_path):
    about, data = clips
    whole = {}
    for i, file in enumerate(sorted(extract(FEMALE, [".manis"], tmp_path / "game").glob("*.manis"))):
        for one in decode(file, tmp_path / f"whole{i}") if b"\x11\xac\x11\xac" in file.read_bytes() else []:
            whole[one] = file.name
    for i, clip in enumerate(about["clips"][::9]):
        alone = tmp_path / f"{i}.bin"
        database = about["databases"][clip["database"]]
        alone.write_bytes(data[clip["offset"]:clip["offset"] + clip["size"]] + data[database["offset"]:database["offset"] + database["size"]])
        [found] = decode(alone, tmp_path / f"alone{i}")
        assert found in whole, clip["name"]
        kind, tracks, samples = struct.unpack_from("<III", found, 8)
        assert kind == 12 and tracks == len(about["layouts"][clip["layout"]])
        rate, = struct.unpack_from("<f", found, 24)
        assert round(clip["seconds"] * rate) in (samples - 1, samples)


def test_every_track_says_which_joint_it_moves(clips):
    about, _ = clips
    joints = [j["name"] for j in about["joints"]]
    walk = next(c for c in about["clips"] if c["name"] == "walk")
    moved = about["layouts"][walk["layout"]]
    assert {"def_c_hips_joint", "def_c_head_joint", "def_l_rearLegUpr_joint"} <= set(moved)
    same = [a == b for a, b in zip(moved, joints) if a]
    assert np.mean(same) > 0.95


def test_only_whole_movements_are_kept(clips):
    names = [c["name"] for c in clips[0]["clips"]]
    assert {"walk", "run", "standidle01"} <= set(names)
    assert len(names) == len(set(names)) > 100
    assert not [n for n in names if "camera" in n or "partial" in n]
    assert "runonspot" not in names         # the same as run, without going anywhere


def test_a_dinosaur_without_its_own_gets_those_it_uses_in_the_game(made):
    said, folder = made[MALE]
    assert said.returncode == 0, said.stderr
    assert json.loads((folder / "clips.json").read_text(encoding="utf-8"))["owner"] == FEMALE


def test_it_notices_when_the_game_has_other_files(clips):
    archive = (places.game_data() / clips[0]["owner"]).with_suffix(".ovl")
    assert clips[0]["ownerSize"] == archive.stat().st_size


def test_animations_in_an_archive_without_a_model_are_for_the_body_that_uses_them(made):
    if APART not in made:
        pytest.skip("needs the mod Ultimasaurus CE")
    said, folder = made[APART]
    assert said.returncode == 0, said.stderr
    about = json.loads((folder / "clips.json").read_text(encoding="utf-8"))
    assert about["owner"].endswith("ultimasaurusceanims")
    assert {n for layout in about["layouts"] for n in layout if n.startswith("def_")} <= {j["name"] for j in about["joints"]}


def test_one_without_any_says_so_and_leaves_nothing_behind(made):
    if WITHOUT not in made:
        pytest.skip("needs the mod Megadootor")
    said, folder = made[WITHOUT]
    assert said.returncode == 1
    assert said.stderr.strip().splitlines()[-1] == "There are no animations for this body in the game."
    assert not folder.exists()
