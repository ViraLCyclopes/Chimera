import numpy as np
import pytest

from core.atlas import Joins, Texels, move
from core.pack import layout
from test_pack import grid

SIZE = 512


def smooth_image(seed, side=256, channels=3):
    y, x = (np.mgrid[:side, :side] + 0.5) / side * 2 * np.pi
    waves = np.random.default_rng(seed).integers(1, 3, (channels, 2))
    return np.stack([127 + 90 * np.sin(a * x + 1) * np.cos(b * y) for a, b in waves], -1).round().astype(np.uint8)


def read(image, uv):
    """Bilinear, wrapping around, v downwards as in the game."""
    h, w = image.shape[:2]
    x, y = uv[:, 0] * w - 0.5, uv[:, 1] * h - 0.5
    x0, y0 = np.floor(x).astype(int), np.floor(y).astype(int)
    fx, fy = (x - x0)[:, None], (y - y0)[:, None]
    at = lambda j, i: image[(y0 + j) % h, (x0 + i) % w].astype(float)
    return (at(0, 0) * (1 - fx) + at(0, 1) * fx) * (1 - fy) + (at(1, 0) * (1 - fx) + at(1, 1) * fx) * fy


@pytest.fixture(scope="module")
def two():
    """Two flat sheets with a texture each, side by side in space, joined along x = 1."""
    left, right = grid(.1, .1, .3, .3, n=8), grid(1.5, .2, .4, .3, n=8)
    old = np.concatenate([left, right])
    source = np.repeat([0, 1], len(left))
    there = np.concatenate([(left - [.1, .1]) / .3, (right - [1.5, .2]) / [.4, .3] + [1, 0]])
    place = np.concatenate([there, np.zeros((*there.shape[:2], 1))], -1)
    seam = np.clip(1 - np.abs(place[:, :, 0] - 1) / 0.4, 0, 1)
    out = layout(old, source, np.ones(len(old)), [256, 256], size=SIZE)
    new = out.apply(old)
    return old, new, source, place, seam, out, Texels(out, new, seam, place, SIZE)


def test_every_spot_keeps_its_old_colour(two):
    old, new, source, *_, texels = two
    images = [smooth_image(1), smooth_image(2)]
    made = move(images, texels)
    assert made.shape == (SIZE, SIZE, 3) and made.dtype == np.uint8
    for s in (0, 1):
        middles = old[source == s].mean(1), new[source == s].mean(1)
        assert np.abs(read(images[s], middles[0]) - read(made, middles[1])).max() < 3


def test_colour_goes_on_past_the_edges(two):
    _, new, source, *_, texels = two
    made = move([np.full((8, 8, 1), 200, np.uint8), np.full((8, 8, 1), 60, np.uint8)], texels)
    assert set(np.unique(made)) == {60, 200}                    # no black anywhere, so none bleeds in at a distance
    corner = np.floor(new[source == 0].reshape(-1, 2).min(0) * SIZE).astype(int) - 3
    assert made[corner[1], corner[0]] == 200


def test_a_texture_someone_lacks_gets_the_neutral_value(two):
    *_, texels = two
    made = move([None, np.full((4, 4, 2), 9, np.uint8)], texels, neutral=(128, 7))
    assert set(map(tuple, made[texels.source == 0])) == {(128, 7)} and set(map(tuple, made[texels.source == 1])) == {(9, 9)}


def test_both_sides_of_a_join_meet(two):
    old, new, source, place, seam, out, texels = two
    made = move([np.full((8, 8, 2), (200, 20), np.uint8), np.full((8, 8, 2), (100, 60), np.uint8)], texels)
    joins = Joins(old, new, source, place, seam)
    done = joins.match(made, texels)
    ring = (np.abs(place[:, :, 0] - 1) < 1e-6)
    values = read(done, new[ring])
    assert np.abs(values - [150, 40]).max() < 6                 # halfway, on both sides
    away = texels.inside & (texels.seam == 0)
    assert away.sum() > 1000 and np.array_equal(done[away], made[away])


def test_mirrored_halves_get_one_answer():
    """Both halves of a body share texture, but join two different things. They can only have one value."""
    half = grid(.1, .1, .3, .3, n=4)
    old = np.concatenate([half, half, grid(.6, .1, .3, .3, n=4)])
    source = np.repeat([0, 0, 1], len(half))
    flat = lambda c, o: np.concatenate([(c - o) / .3, np.zeros((*c.shape[:2], 1))], -1)
    place = np.concatenate([flat(half, [.1, .1]) * [-1, 1, 1] + [1, 0, 0], flat(half, [.1, .1]) + [5, 0, 0], flat(old[-len(half):], [.6, .1]) + [1, 0, 0]])
    seam = (np.abs(place[:, :, 0] - 1) < 1e-6).astype(float)
    out = layout(old, source, np.ones(len(old)), [256, 256], size=SIZE)
    new = out.apply(old)
    texels = Texels(out, new, seam, place, SIZE)
    joins = Joins(old, new, source, place, seam)
    assert len(np.unique(joins.source)) == 2
    done = joins.match(move([np.full((8, 8, 1), 80, np.uint8), np.full((8, 8, 1), 160, np.uint8)], texels), texels)
    assert 80 <= done[texels.source == 0].min() and done[texels.source == 1].max() <= 160


def test_nothing_joined_changes_nothing(two):
    old, new, source, place, seam, _, texels = two
    made = move([smooth_image(1), smooth_image(2)], texels)
    assert np.array_equal(Joins(old, new, source, place, seam * 0).match(made, texels), made)


def test_flatten_fades_to_the_neutral_value(two):
    *_, texels = two
    made = move([np.full((8, 8, 2), 200, np.uint8)] * 2, texels)
    done = texels.flatten(made, 128)
    at_join = texels.inside & (texels.seam > 0.98)
    assert np.abs(done[at_join].astype(int) - 128).max() <= 2
    away = texels.inside & (texels.seam < 0.5)
    assert (done[away] == 200).all()                            # only close to the join, or folds nearby would be lost
