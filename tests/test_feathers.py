"""An import keeps what feathers look like: their colours, and the shared cards that cut them out."""
import json
import struct
import subprocess
import sys

import numpy as np
import pytest
from PIL import Image

from core import places
from core.archive import family
from helpers import P, ROOT

QUILLS, OWN_CARDS, HAIR, BONE = (P + "atrociraptor/male/atrociraptor_male", "contentpdlc1/dinosaurs/land/austroraptor/female/austroraptor_female",
                                 P + "lystrosaurus/female/lystrosaurus_female", P + "psittacosaurus/female/psittacosaurus_female")


@pytest.fixture(scope="module")
def imported(tmp_path_factory):
    """By model id, the folder of each."""
    folder = tmp_path_factory.mktemp("import")
    (folder / "library").mkdir()
    (folder / "unfinished").mkdir()
    ones = [{"entry": {"modelId": m, "displayName": m}, "files": [str(f) for f in family((places.game_data() / m).with_suffix(".ovl"))]}
            for m in (QUILLS, OWN_CARDS, HAIR, BONE)]
    job = folder / "unfinished" / "job.json"
    job.write_text(json.dumps({"library": str(folder / "library"), "dinosaurs": ones}), encoding="utf-8")
    with subprocess.Popen([sys.executable, "-I", str(ROOT / "import_dinosaurs.py"), str(job)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, encoding="utf-8") as p:
        said = [json.loads(line) for line in p.stdout]
    assert [s["problem"] for s in said] == [None] * 4
    return {m: folder / "library" / m.replace("/", "__") for m in (QUILLS, OWN_CARDS, HAIR, BONE)}


def pieces(folder):
    """Material -> (is it skin, positions, triangles, UVs on the dinosaur's own picture, UVs on the cards or None)."""
    data = (folder / "body.glb").read_bytes()
    length, = struct.unpack_from("<I", data, 12)
    head, blob = json.loads(data[20:20 + length]), data[28 + length:]

    def read(number):
        about = head["accessors"][number]
        kind, columns = {5126: "<f4", 5125: "<u4", 5123: "<u2"}[about["componentType"]], int(about["type"][-1]) if about["type"] != "SCALAR" else 1
        return np.frombuffer(blob, kind, about["count"] * columns, head["bufferViews"][about["bufferView"]]["byteOffset"]).reshape(-1, columns)

    out = {}
    for p in head["meshes"][0]["primitives"]:
        a = p["attributes"]
        out[head["materials"][p["material"]]["name"]] = (p["extras"]["skin"], read(a["POSITION"]), read(p["indices"]).reshape(-1, 3), read(a["TEXCOORD_0"]),
                                                         read(a["TEXCOORD_1"]) if "TEXCOORD_1" in a else None)
    return out


def at(picture, uvs):
    values = np.array(picture)
    high, wide = values.shape[:2]
    return values[(uvs[:, 1] % 1 * high).astype(int).clip(0, high - 1), (uvs[:, 0] % 1 * wide).astype(int).clip(0, wide - 1)]


# How much of a card's area is there: a quill is a solid shape, a feather is cut out at its edge, and hairs are single lines.
@pytest.mark.parametrize("model, material, least, most", [(QUILLS, "Atrociraptor_Male_Quills", 1, 1), (OWN_CARDS, "Austroraptor_Feathers", 0.3, 0.95),
                                                          (HAIR, "Lystrosaurus_Feathers", 0.01, 0.3)])
def test_feathers_come_with_their_colour_and_their_cards(imported, model, material, least, most):
    skin, _, triangles, _, cards = pieces(imported[model])[material]
    assert not skin and cards is not None
    colour, picture = (Image.open(imported[model] / f"{material.lower()}.{kind}.png") for kind in ("colour", "cards"))
    assert (colour.mode, picture.mode) == ("RGB", "RGBA")
    inside = np.random.default_rng(1).dirichlet([1, 1, 1], 20)
    seen = at(picture, np.einsum("sk,tkc->tsc", inside, cards[triangles]).reshape(-1, 2))[:, 3] > 127
    assert least <= seen.mean() <= most
    if most < 1:
        assert (at(picture, cards)[:, 3] > 127).mean() < seen.mean()        # there is less at the corners than between them


def test_hair_has_no_colour_of_its_own_on_the_cards(imported):
    picture = np.array(Image.open(imported[HAIR] / "lystrosaurus_feathers.cards.png"))
    assert (np.ptp(picture[..., :3], axis=2) <= 1).all()


def test_the_skin_has_no_cards(imported):
    for folder in imported.values():
        [cards] = [p[4] for p in pieces(folder).values() if p[0]]
        assert cards is None


def test_other_pieces_only_have_a_colour(imported):
    loose = {name: p for name, p in pieces(imported[BONE]).items() if not p[0]}
    assert loose
    for name, piece in loose.items():
        assert piece[4] is None
        assert Image.open(imported[BONE] / f"{name.lower()}.colour.png").mode == "RGB"
        assert not (imported[BONE] / f"{name.lower()}.cards.png").exists()


def test_the_entry_names_every_picture(imported):
    for folder in imported.values():
        assert sorted(json.loads((folder / "entry.json").read_text(encoding="utf-8"))["textures"]) == sorted(f.name for f in folder.glob("*.png"))
