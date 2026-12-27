import numpy as np
import pytest
from PIL import Image

from core.bundle import JoinError, join
from helpers import P, edited_hybrid, open_edges_near_seams


def test_sources_match_the_hybrid(new_hybrid):
    assert new_hybrid.sources[0] == P + "ankylodocus/ankylodocus"
    assert set(new_hybrid.sources[1:]) == {
        P + "albertosaurus/female/albertosaurus_female", P + "diplodocus/female/diplodocus_female",
        P + "brachiosaurus/female/brachiosaurus_female", P + "dreadnoughtus/dreadnoughtus",
        P + "dimetrodon/female/dimetrodon_female"}
    assert new_hybrid.problems == {}


def test_geometry_is_sound(new_hybrid):
    n = len(new_hybrid.skeleton.names)
    for p in new_hybrid.pieces:
        assert np.isfinite(p.positions).all()
        assert p.triangles.min() >= 0 and p.triangles.max() < len(p.positions)
        assert p.joints.max() < n
        np.testing.assert_allclose(p.weights.sum(1), 1, atol=1e-4)


def test_skin_is_closed_across_the_joins(new_hybrid, already_open):
    assert sum((p.seam > 0).sum() for p in new_hybrid.pieces) > 0
    assert open_edges_near_seams(new_hybrid, already_open) == 0


def test_base_is_the_untouched_ankylodocus(new_hybrid):
    assert len(new_hybrid.base_skeleton.names) == 134
    assert not new_hybrid.base_skeleton.from_donor.any()


def test_painted_colour_exists_per_source(new_hybrid):
    for i in range(6):
        assert Image.open(new_hybrid.folder / f"painted/{i}.png").size == (1024, 1024)


def test_missing_donor_is_named(tmp_path):
    f = edited_hybrid(tmp_path, head="content0/dinosaurs/land/nosuch/nosuch")
    with pytest.raises(JoinError, match="nosuch"):
        join(f, tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_a_pattern_that_is_off_is_passed_on(tmp_path, new_hybrid):
    f = edited_hybrid(tmp_path, parts={}, pattern=False)
    assert new_hybrid.pattern
    assert not join(f, tmp_path / "female").pattern
    assert join(f, tmp_path / "male", "male").pattern


def test_refused_part_is_reported(tmp_path):
    # two-legged arms on a four-legged body
    f = edited_hybrid(tmp_path, arms=P + "albertosaurus/female/albertosaurus_female")
    b = join(f, tmp_path / "out")
    assert list(b.problems) == ["arms"]
    assert P + "albertosaurus/female/albertosaurus_female" in b.sources   # still the head


def test_no_swapped_parts_gives_the_plain_base(tmp_path):
    b = join(edited_hybrid(tmp_path, parts={}), tmp_path / "out")
    np.testing.assert_array_equal(b.pieces[0].positions, b.base_pieces[0].positions)


def test_open_edge_check_sees_a_missing_triangle(new_hybrid, already_open):
    """The check itself: taking one triangle away at a join must show."""
    skin = next(p for p in new_hybrid.pieces if (p.seam[p.triangles] > 0.5).all(1).any())
    keep = skin.triangles
    skin.triangles = np.delete(keep, np.flatnonzero((skin.seam[keep] > 0.5).all(1))[0], axis=0)
    try:
        assert open_edges_near_seams(new_hybrid, already_open) > 0
    finally:
        skin.triangles = keep


def test_sliders_change_the_shape_and_can_be_left_out(tmp_path):
    f = edited_hybrid(tmp_path, parts={"tail": {"length": 150}})
    assert "150" in f.read_text()
    reach = [np.ptp(join(f, tmp_path / s, sliders=s).pieces[0].positions[:, 1]) for s in ("all", "thickness")]
    assert reach[0] > reach[1] + 1
