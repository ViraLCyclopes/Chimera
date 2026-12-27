"""cobra-tools without its Oodle library gets the one from the player's game."""
import pytest

from core import cobra


@pytest.fixture
def places(tmp_path, monkeypatch):
    """A cobra-tools without the library, and a game with one."""
    (tmp_path / "tools" / "generated" / "formats" / "ovl").mkdir(parents=True)
    (tmp_path / "tools" / "modules" / "formats" / "utils" / "oodle").mkdir(parents=True)
    (tmp_path / "game" / "Win64" / "ovldata").mkdir(parents=True)
    monkeypatch.setenv("CHIMERA_COBRA", str(tmp_path / "tools"))
    monkeypatch.setenv("CHIMERA_GAME", str(tmp_path / "game"))
    return tmp_path


@pytest.mark.parametrize("where", ["game", "game/Win64"])
def test_it_takes_the_library_of_the_chosen_game(places, where):
    (places / where / "oo2core_9_win64.dll").write_bytes(b"the player's")
    cobra.check()
    folder = places / "tools/modules/formats/utils/oodle"
    assert [f.name for f in folder.iterdir()] == ["oo2core_8_win64.dll"]
    assert (folder / "oo2core_8_win64.dll").read_bytes() == b"the player's"


def test_it_says_when_the_game_has_none(places):
    with pytest.raises(FileNotFoundError, match="verify"):
        cobra.check()


def test_it_says_when_cobra_tools_is_gone(places, monkeypatch):
    monkeypatch.setenv("CHIMERA_COBRA", str(places / "nothing"))
    with pytest.raises(FileNotFoundError, match="cobra-tools is not at"):
        cobra.check()
