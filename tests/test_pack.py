import numpy as np
import pytest
from scipy.spatial import cKDTree

from core.pack import layout


def grid(x, y, w, h, n=6, flip=False):
    """An island of triangles over a rectangle: its corner UVs, (t,3,2)."""
    u, v = np.meshgrid(np.linspace(0, w, n + 1), np.linspace(0, h, n + 1))
    p = np.stack([w - u if flip else u, v], -1) + [x, y]
    a, b, c, d = p[:-1, :-1], p[:-1, 1:], p[1:, 1:], p[1:, :-1]
    return np.concatenate([np.stack([a, b, c], 2).reshape(-1, 3, 2), np.stack([a, c, d], 2).reshape(-1, 3, 2)])


def laid(islands, sources, areas=None, side=1024, **kw):
    corners = np.concatenate(islands)
    source = np.repeat(sources, [len(i) for i in islands])
    area = np.concatenate([np.full(len(i), a / len(i)) for i, a in zip(islands, areas or [1] * len(islands))])
    out = layout(corners, source, area, [side] * (max(sources) + 1), **kw)
    owner = np.repeat(np.arange(len(islands)), [len(i) for i in islands])
    return out, out.apply(corners), corners, owner


def dense(corners):
    """Points all over the triangles."""
    a, b = np.random.default_rng(1).random((2, 60))
    a, b = np.where(a + b > 1, 1 - a, a), np.where(a + b > 1, 1 - b, b)
    return (corners[:, None, 0] * (1 - a - b)[:, None] + corners[:, None, 1] * a[:, None] + corners[:, None, 2] * b[:, None]).reshape(-1, 2)


def test_islands_that_share_texture_stay_together():
    left, right = grid(.1, .1, .2, .3), grid(1.1, .1, .2, .3, flip=True)      # one square further, as the Dimetrodon's
    out, new, _, owner = laid([left, right, grid(.6, .6, .1, .1)], [0, 0, 0])
    assert len(out.offsets) == 2
    # the same spot of the old texture is the same spot of the new one
    assert np.abs(np.sort(new[owner == 0].reshape(-1, 2), 0) - np.sort(new[owner == 1].reshape(-1, 2), 0)).max() < 1e-6


def test_everything_fits_without_touching():
    rng = np.random.default_rng(0)
    islands = [grid(*rng.random(2) * .5, *(.03 + rng.random(2) * .25)) for _ in range(12)]
    out, new, _, owner = laid(islands, list(range(12)))
    assert new.min() >= 0 and new.max() <= 1
    for i in range(12):
        near = cKDTree(dense(new[owner != i])).query(dense(new[owner == i]))[0].min()
        assert near * 2048 >= 8


def test_islands_only_move_and_grow_evenly():
    out, new, old, owner = laid([grid(.1, .2, .3, .2), grid(.5, .5, .2, .4)], [0, 1])
    for i in range(2):
        a, b = old[owner == i], new[owner == i]
        np.testing.assert_allclose(b[:, 1] - b[:, 0], (a[:, 1] - a[:, 0]) * out.scales[i], atol=1e-6)


def test_the_same_every_time():
    islands = [grid(.1, .1, .3, .2), grid(.1, .5, .2, .2), grid(.6, .1, .1, .6)]
    a, b = (laid(islands, [0, 1, 2])[1] for _ in range(2))
    assert np.array_equal(a, b)


def test_no_detail_is_lost_and_the_coarse_ones_get_the_spare_room():
    # equal textures, but the second covers 25 times the skin
    out, *_ = laid([grid(0, 0, .3, .3), grid(0, 0, .3, .3)], [0, 1], areas=[1, 25])
    kept = out.scales * 2048 / 1024
    assert kept.min() >= 1 and kept[1] > 1.5 * kept[0]


def test_too_much_for_one_square_shrinks_evenly():
    out, new, _, _ = laid([grid(0, 0, .98, .98)] * 6, list(range(6)), side=2048)
    assert np.ptp(out.scales) < 1e-9 and 0.25 < out.scales[0] < 0.42
    assert new.min() >= 0 and new.max() <= 1


def test_triangles_without_any_uv_room_do_no_harm():
    out, new, _, _ = laid([grid(.1, .1, .3, .3), np.zeros((4, 3, 2))], [0, 0])
    assert np.isfinite(new).all()


@pytest.mark.parametrize("count", [1, 2])
def test_one_dinosaur_alone_works(count):
    _, new, _, _ = laid([grid(0, 0, .4, .9)] * count, [0] * count)
    assert new.min() >= 0 and new.max() <= 1
