import json
from pathlib import Path

import numpy as np
import pytest

from core.layers import HORN, MOUTH, SKIN, SWATCHES, Layer, choose, covering, mask_for, merge, read, shown, unlike
from helpers import P


def layer(number, swatch="swatch_raptor_scales_01", tile=0.1, relief=0.02, remap=0):
    return Layer(number, swatch, number - 1, {"pHeightScale": [relief], "pRemapLutIndex": [remap]}, True, tile)


def source(*layers, share=None):
    """Layers and how much of the whole skin each one shows on."""
    return list(layers), np.array(share or [0.05] * len(layers))


SKINS = ["swatch_raptor_scales_01", "swatch_thero_trex_lumpyskin", "swatch_sauro_brachio_largeskin", "swatch_cera_tri_scales",
         "swatch_thero_spino_longscales", "swatch_orni_cory_leatherscales", "swatch_thyreo_stego_square", "swatch_thero_deino_crown"]


def test_mask_and_what_it_covers_are_each_others_inverse():
    m = np.linspace(0, 1, 256)
    b = covering(m)
    assert b[0] == 0 and b[-1] == 1 and b[128] == pytest.approx(0.5, abs=0.01) and (np.diff(b) >= 0).all()
    np.testing.assert_allclose(covering(mask_for(b)), b, atol=1e-6)


def test_only_what_lies_on_top_shows():
    masks = np.array([[1, 0, 0], [1, 1, 0], [1, 0.5, 1]], float)
    np.testing.assert_allclose(shown(masks), [[1, 0, 0], [0, 1, 0], [0, 0, 1]], atol=1e-6)


def test_the_bodys_layers_keep_their_numbers():
    base = source(*(layer(i + 1, SKINS[i % 8], tile=.05 * (i + 1)) for i in range(10)))
    donor = source(layer(1, SKINS[1], .4), layer(2, SKINS[2], .02))
    c = choose([base, donor])
    assert all(c.slots[i] == (0, i) for i in range(10))
    assert c.goes[0] == list(range(10))
    assert c.goes[1][0] is not None and c.goes[1][0] >= 10      # enough room: the donor's get places of their own
    assert c.exact == pytest.approx(1)


def test_a_new_layer_can_go_before_one_already_placed():
    base = source(*(layer(i + 1, SKINS[i % 8], tile=.05 * (i + 1)) for i in range(4)))
    donor = source(*(layer(i + 1, SKINS[(i * 3) % 8], tile=2.5 * 1.3 ** i) for i in range(12)), share=[.01 * (i + 1) for i in range(12)])
    c = choose([base, donor])
    assert c.goes[1] == list(range(4, 16)) and c.exact == pytest.approx(1)


def test_a_free_number_is_used_and_an_unused_layer_gives_way():
    base = source(*(layer(i + 1, SKINS[i % 8], tile=.05 * (i + 1)) for i in range(16)), share=[.05] * 15 + [0])
    c = choose([base, source(layer(1, "swatch_thero_raptor_dotdetail", 3.0), share=[.2])])
    assert c.goes[0][:15] == list(range(15)) and c.goes[0][15] is None
    assert c.goes[1] == [15] and c.slots[15] == (1, 0)


def test_the_same_swatch_merges_before_another_one():
    base = source(*(layer(i + 1, SKINS[i % 8], tile=.1) for i in range(16)), share=[.05] * 16)
    c = choose([base, source(layer(1, SKINS[3], .12), share=[.01])])
    assert base[0][c.goes[1][0]].swatch == SKINS[3]


def test_at_most_sixteen_and_the_smallest_give_way():
    sources = [source(*(layer(i + 1, SKINS[(i + s) % 8], tile=.03 * 1.7 ** ((i * 5 + s) % 9)) for i in range(16)),
                      share=[.001 if i % 4 == 3 else .02 for i in range(16)]) for s in range(5)]
    c = choose(sources)
    assert len(c.slots) == 16 and c.exact == pytest.approx(16 * .02 / (5 * (12 * .02 + 4 * .001)))      # the most there can be
    for goes in c.goes:
        used = [g for g in goes if g is not None]
        assert used == sorted(used)                              # drawn in the order they had


def test_a_layer_along_the_uvs_has_another_size_on_another_part():
    """It repeats per step in the UV map, and a step is longer on a part that got little room there."""
    along = Layer(1, SKINS[0], 0, {"pHeightScale": [.02]}, False, .1, per_uv=2.0)
    near, far = (Layer(1, SKINS[0], 0, {"pHeightScale": [.02]}, True, t, per_uv=6.0) for t in (.3, .1))
    assert unlike(near, along) < unlike(far, along)             # .1 m there is .3 m here
    assert unlike(far, Layer(1, SKINS[0], 0, {}, True, .1)) < unlike(near, Layer(1, SKINS[0], 0, {}, True, .1))


def new_hybrid():
    """The 45 layers of the "New hybrid" fixture, and the share of the skin each is on."""
    every = json.loads((Path(__file__).parent / "fixtures/new_hybrid_layers.json").read_text(encoding="utf-8"))
    share = [[x.pop("share") for x in own] for own in every]
    return [[Layer(**x) for x in own] for own in every], share


def test_pebbles_do_not_turn_into_wrinkles():
    """The Ankylodocus' shoulder scales once became the Dreadnoughtus' neck wrinkles, which have the same size and depth."""
    every, share = new_hybrid()
    body = {x.number: x for x in every[0]}
    neck = next(x for x in every[4] if x.number == 5)
    assert unlike(body[7], body[6]) < unlike(body[7], neck)
    c = choose([(own, np.array(s)) for own, s in zip(every, share)])
    for x, slot in zip(every[0], c.goes[0]):
        if x.number in (6, 7, 8) and slot is not None:
            s, i = c.slots[slot]
            assert SWATCHES[every[s][i].swatch]["lines"] < 0.35, (x.number, every[s][i].swatch)


def test_teeth_and_claws_share_bone_or_nail():
    """Either will do for both, so the places go to scales."""
    every, share = new_hybrid()
    c = choose([(own, np.array(s)) for own, s in zip(every, share)])
    kinds = [every[slot[0]][slot[1]].kind for slot in c.slots if slot]
    assert kinds.count(HORN) == 1 and kinds.count(MOUTH) == 1
    for own, on, goes in zip(every, share, c.goes):
        for x, much, slot in zip(own, on, goes):
            if x.kind != SKIN and much:
                assert every[c.slots[slot][0]][c.slots[slot][1]].kind == x.kind


@pytest.mark.parametrize("swatch", ["swatch_mouth_flesh", "swatch_nail"])
def test_a_mouth_or_claw_that_is_hardly_seen_still_gets_its_layer(swatch):
    base = source(*(layer(i + 1, SKINS[i % 8], tile=.1 * (i + 1)) for i in range(16)), share=[.05] * 16)
    donor = source(layer(1, SKINS[0]), layer(2, swatch), layer(3, "swatch_thero_galli_scales"), share=[.2, .0002, .0002])
    c = choose([base, donor])
    assert c.slots[c.goes[1][1]] == (1, 1) and c.goes[1][2] is None


def test_the_search_does_not_get_stuck():
    """One step at a time ends at 0.0490."""
    every, share = new_hybrid()
    c = choose([(own, np.array(s)) for own, s in zip(every, share)])
    assert sum(s * (x or 0) for own, costs in zip(share, c.costs) for s, x in zip(own, costs)) < 0.0465


def test_bone_nail_and_mouth_never_become_skin():
    kinds = ["swatch_bone", "swatch_nail", "swatch_mouth_flesh"]
    base = source(*(layer(i + 1, SKINS[i % 8]) for i in range(14)), layer(15, "swatch_bone"), layer(16, "swatch_mouth_flesh"))
    donor = source(layer(1, SKINS[0]), *(layer(i + 2, k) for i, k in enumerate(kinds)))
    crowded = source(*(layer(i + 1, SKINS[(i * 3) % 8], tile=.5) for i in range(16)), share=[.05] * 16)
    c = choose([base, donor, crowded])
    every = [base, donor, crowded]
    for (layers, _), goes in zip(every, c.goes):
        for a, slot in zip(layers, goes):
            if slot is None:
                continue
            s, i = c.slots[slot]
            b = every[s][0][i]
            assert (a.swatch in kinds) == (b.swatch in kinds)
            assert (a.swatch == "swatch_mouth_flesh") == (b.swatch == "swatch_mouth_flesh")


def test_merged_masks_cover_what_the_layers_did():
    masks = np.random.default_rng(0).integers(0, 256, (400, 3)).astype(np.uint8)
    out = merge(masks, [4, 9, 4])
    assert out.shape == (400, 16) and out.dtype == np.uint8
    assert np.array_equal(out[:, 9], masks[:, 1])                # one layer alone: not touched at all
    b = covering(masks / 255)
    np.testing.assert_allclose(covering(out[:, 4] / 255), 1 - (1 - b[:, 0]) * (1 - b[:, 2]), atol=0.02)
    assert out[:, [0, 1, 2, 3, 5, 15]].max() == 0
    assert merge(masks, [None, 2, None])[:, 2].tolist() == masks[:, 1].tolist()


@pytest.fixture(scope="module")
def game(tmp_path_factory):
    from core.gamefiles import textures
    t = tmp_path_factory.mktemp("layers")
    return {n: textures(P + m, t / n, t / "work", n)
            for n, m in (("ankylodocus", "ankylodocus/ankylodocus"), ("diplodocus", "diplodocus/female/diplodocus_female"))}


def test_reading_the_games_own_lists(game):
    body = read(game["ankylodocus"].folder, "ankylodocus", radius=9.8, size=1, metres_per_uv=11)
    assert [x.number for x in body.layers] == list(range(1, 17)) and [x.channel for x in body.layers] == list(range(16))
    second = body.layers[1]
    assert second.swatch == "swatch_bone" and second.projected
    assert second.tile == pytest.approx(9.8 / (6.11 * 10.07) ** 0.5, rel=1e-3)
    assert body.masks.shape == (1024, 1024, 16) and body.masks[..., 0].mean() == pytest.approx(217, abs=2)

    neck = read(game["diplodocus"].folder, "diplodocus", radius=14.5, size=2, metres_per_uv=11)
    assert len(neck.layers) == 12 and neck.masks.shape[2] == 12
    flat = [x for x in neck.layers if not x.projected]
    for x in flat:
        assert x.tile == pytest.approx(11 / np.sqrt(np.prod(x.params["pUVTile"])), rel=1e-3)
    assert body.height_scale == pytest.approx(0.7) and neck.normal_contrast == pytest.approx(0.4)


def test_a_dinosaur_without_layers_is_no_problem(tmp_path):
    empty = read(tmp_path, "nothing", radius=1, size=1, metres_per_uv=1)
    assert empty.layers == [] and empty.masks is None
    c = choose([(empty.layers, np.zeros(0)), source(layer(1))])
    assert c.goes == [[], [c.goes[1][0]]] and c.goes[1][0] is not None


def test_nobody_has_layers():
    c = choose([([], np.zeros(0)), ([], np.zeros(0))])
    assert c.slots == [None] * 16 and c.goes == [[], []]
