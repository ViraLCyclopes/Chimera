import shutil

import pytest

from core import places
from core.gamefiles import GameFileError, extract, textures
from helpers import P

ANKYLODOCUS = P + "ankylodocus/ankylodocus"


def snapshot(folder):
    return sorted((f.name, f.stat().st_size, f.stat().st_mtime_ns) for f in folder.iterdir())


def test_archive_is_read_from_a_copy(tmp_path):
    live = places.game_data() / "Content0/Dinosaurs/Land/Ankylodocus"
    before = snapshot(live)
    out = extract(ANKYLODOCUS, [".ms2"], tmp_path)
    assert (out / "models.ms2").is_file() and tmp_path in out.parents
    assert snapshot(live) == before


def test_all_original_textures_come_along(tmp_path):
    t = textures(ANKYLODOCUS, tmp_path / "t", tmp_path / "w")
    names = [f.name for f in t.folder.iterdir()]
    for kind in ("pbasediffusetexture", "pbasenormaltexture", "pbaseaotexture", "playered_blendweights",
                 "playered_warpoffset", "u_basepatternmap"):
        assert any(kind in n and n.endswith(".png") for n in names), kind
        assert any(kind in n and n.endswith(".tex") for n in names), kind
    assert sum("playered_blendweights" in n and n.endswith(".png") for n in names) == 16
    assert t.diffuse.exists() and t.normal.exists() and t.ao.exists()


def test_layer_list_and_its_settings_come_along(tmp_path):
    t = textures(ANKYLODOCUS, tmp_path / "t", tmp_path / "w")
    names = [f.name.lower() for f in t.folder.iterdir()]
    assert sum(n.endswith("layers.dinosaurmateriallayers") for n in names) == 1
    assert all(f"ankylodocus_layer_{i:02d}.fgm" in names for i in range(1, 17)) and "ankylodocus.fgm" in names


def test_female_without_textures_uses_the_males(tmp_path):
    t = textures(P + "brachiosaurus/female/brachiosaurus_female", tmp_path / "t", tmp_path / "w")
    assert t.came_from.lower().endswith("brachiosaurus_male") and t.diffuse.exists()


def test_a_body_the_game_does_not_have_is_named(tmp_path):
    with pytest.raises(GameFileError, match="nosuch"):
        textures(P + "nosuch/nosuch", tmp_path / "t", tmp_path / "w")


@pytest.fixture
def replaced(tmp_path, monkeypatch):
    """A game in which a mod has put something else in the Dreadnoughtus' place, and the folder with the original."""
    model = P + "dreadnoughtus/dreadnoughtus"
    real, game = (places.game_data() / model).parent, tmp_path / "game/Win64/ovldata" / model
    shutil.copytree(real, tmp_path / "originals")
    shutil.copytree(real, game.parent)
    with open(game.with_suffix(".ovl"), "ab") as f:
        f.write(b"changed")
    monkeypatch.setenv("CHIMERA_GAME", str(tmp_path / "game"))
    monkeypatch.setenv("CHIMERA_ORIGINALS", str(tmp_path / "none"))
    return model, tmp_path / "originals"


def test_an_archive_a_mod_replaced_is_refused(replaced, tmp_path):
    with pytest.raises(GameFileError, match="Dreadnoughtus.*no longer the one that was imported.*folder of originals"):
        extract(replaced[0], [".ms2"], tmp_path / "w")


def test_a_kept_original_is_used_instead_of_a_replaced_archive(replaced, tmp_path, monkeypatch):
    monkeypatch.setenv("CHIMERA_ORIGINALS", str(replaced[1]))
    assert (extract(replaced[0], [".ms2"], tmp_path / "w") / "models.ms2").is_file()
    used = next((tmp_path / "w").rglob("*.ovl"))
    assert used.stat().st_size == (replaced[1] / "Dreadnoughtus.ovl").stat().st_size
