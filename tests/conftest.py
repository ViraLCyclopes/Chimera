import pytest

from core import places
from core.bundle import _build_program, join
from helpers import FIXTURE, edited_hybrid, open_edges, uv_edges


@pytest.fixture(scope="session", autouse=True)
def library():
    if not places.library().is_dir():
        pytest.skip("import the dinosaurs of the test hybrid first")
    _build_program()        # once, before several exports want it at the same time


@pytest.fixture(scope="session")
def new_hybrid(tmp_path_factory):
    return join(FIXTURE, tmp_path_factory.mktemp("bundle") / "new")


@pytest.fixture(scope="session")
def originals(new_hybrid, tmp_path_factory):
    """Each source's own body, untouched, in the order of new_hybrid.sources."""
    folder = tmp_path_factory.mktemp("originals")
    return [join(edited_hybrid(folder, parts={}, body=s), folder / str(i)) for i, s in enumerate(new_hybrid.sources)]


@pytest.fixture(scope="session")
def already_open(originals):
    found = set()
    for i, body in enumerate(originals):
        skin = [p for p in body.base_pieces if p.is_skin]
        raw, owner, _ = open_edges(skin)
        found |= {(i, *e[1:]) for e in uv_edges(skin, raw, owner)}
    return found


@pytest.fixture(scope="session")
def thick(tmp_path_factory):
    """The same hybrid as bend() takes it: size and length sliders left out."""
    return join(FIXTURE, tmp_path_factory.mktemp("thick") / "new", sliders="thickness")


@pytest.fixture(scope="session")
def bent(thick):
    from core.bend import bend
    return bend(thick)
