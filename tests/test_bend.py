import numpy as np
import pytest

from core.bend import bend
from core.bundle import join
from helpers import (P, edited_hybrid, eye_fit, flipped_share, joint_error, mouth_opening, normal_drift, open_edges_near_seams,
                     own_head_error, own_vertex_error, points_of, sole, stretch, subtree, tail_tip, weight_of)


def test_plain_base_does_not_move(tmp_path):
    plain = join(edited_hybrid(tmp_path, parts={}), tmp_path / "out", sliders="thickness")
    out = bend(plain)
    np.testing.assert_allclose(out.pieces[0].positions, plain.base_pieces[0].positions, atol=1e-5)
    np.testing.assert_allclose(out.pieces[0].weights.sum(1), 1, atol=1e-6)


def test_body_skin_stays_where_the_base_has_it(bent, thick):
    assert own_vertex_error(bent, thick) < 1e-3


def test_every_weight_is_on_a_real_base_bone(bent, thick):
    for p in bent.pieces:
        assert p.joints.shape[1] == 4 and p.joints.max() < len(thick.base_skeleton.names)
        assert np.isfinite(p.positions).all() and (p.weights >= 0).all()
        np.testing.assert_allclose(p.weights.sum(1), 1, atol=1e-4)


def test_joins_stay_closed(bent, already_open):
    assert open_edges_near_seams(bent, already_open) == 0


@pytest.mark.parametrize("bone", ["def_l_frontLegLwr_joint", "def_r_frontFoot_joint", "def_l_rearLegLwr_joint",
                                  "def_r_rearFoot_joint", "def_c_neck4_joint", "def_c_jaw_joint"])
def test_donor_joints_land_on_base_joints(bent, thick, bone):
    assert joint_error(bent, thick, bone) < 0.03             # metres


@pytest.mark.parametrize("foot", ["def_l_frontFoot_joint", "def_r_frontFoot_joint", "def_l_rearFoot_joint", "def_r_rearFoot_joint"])
def test_soles_are_on_the_bases_ground(bent, thick, foot):
    base = thick.base_skeleton
    assert abs(sole(bent.pieces, base, foot) - sole(thick.base_pieces, base, foot)) < 0.01


def test_tail_uses_all_six_base_joints_and_ends_where_the_bases_does(bent, thick):
    base = thick.base_skeleton
    for i in range(1, 7):
        assert weight_of(bent.pieces, [base.names.index(f"def_c_tail{i}_joint")]).sum() > 0
    assert abs(tail_tip(bent.pieces, base) - tail_tip(thick.base_pieces, base)) < 0.10


def test_lips_follow_head_and_jaw(bent, thick):
    lips = [i for i, n in enumerate(thick.base_skeleton.names) if "lip" in n.lower()]
    assert weight_of(bent.pieces, lips).max() == 0
    assert bent.folded["def_l_lipLwr4_joint"] == "def_c_jaw_joint"
    assert bent.folded["def_l_lipUpr4_joint"] == "def_c_head_joint"


def test_mouth_rests_about_as_open_as_the_bases(bent, thick):
    # measured between the edges, so the Albertosaurus's teeth count and may just cross when it closes
    before = mouth_opening(thick.pieces, thick.skeleton)
    want = mouth_opening(thick.base_pieces, thick.base_skeleton)
    assert before > want + 5                                 # why the jaw is turned on its own
    assert -8 < mouth_opening(bent.pieces, thick.base_skeleton) - want < 3


def test_head_skin_does_not_hang_on_a_bone_far_down_the_neck(bent, thick):
    """Joining puts the back of the Albertosaurus's head on joint 4 of the Diplodocus's 7."""
    base = thick.base_skeleton
    skull = weight_of(bent.pieces, subtree(base, "def_c_head_joint")) > 0.4
    assert skull.sum() > 1000
    low_neck = [base.names.index(f"def_c_neck{k}_joint") for k in range(1, 5)]
    assert weight_of(bent.pieces, low_neck)[skull].max() == 0


@pytest.mark.parametrize("side", "lr")
def test_eyes_sit_on_the_bases_eye_joints_inside_their_sockets(bent, thick, side):
    assert joint_error(bent, thick, f"def_{side}_eye_joint") < 0.005
    before = eye_fit(thick.pieces, thick.skeleton, side)
    assert abs(eye_fit(bent.pieces, thick.base_skeleton, side) / before - 1) < 0.10


def test_no_triangle_turns_inside_out(bent, thick):
    assert flipped_share(bent, thick) < 0.002


def test_shading_follows_the_bent_surface(bent, thick):
    assert normal_drift(bent, thick) < 5


def holds_together(pieces, b):
    """In the test pose no join stretches over 3 times, and nothing else more than the base's own mesh does."""
    at_joins, elsewhere = stretch(pieces, b.base_skeleton)
    of_base = stretch(b.base_pieces, b.base_skeleton)[1]
    print(f"stretch: joins {at_joins:.2f}, elsewhere {elsewhere:.2f}, base {of_base:.2f}")
    return at_joins < 3 and elsewhere <= max(of_base, 3)


def test_skin_holds_together_in_motion(bent, thick):
    assert holds_together(bent.pieces, thick)


LAND = P
OTHERS = {
    "theropod": (LAND + "allosaurus/allosaurus", dict(
        head=LAND + "carnotaurus/female/carnotaurus_female", legs=LAND + "albertosaurus/female/albertosaurus_female",
        arms=LAND + "deinonychus/female/deinonychus_female", tail=LAND + "baryonyx/female/baryonyx_female")),
    "own head on another neck": (LAND + "ankylodocus/ankylodocus", dict(neck=LAND + "diplodocus/female/diplodocus_female")),
    "another head on the own neck": (LAND + "ankylodocus/ankylodocus", dict(head=LAND + "albertosaurus/female/albertosaurus_female")),
}


@pytest.mark.parametrize("case", OTHERS)
def test_other_hybrids_bend_too(tmp_path, case):
    body, donors = OTHERS[case]
    parts = {k: {"modelId": v, "name": k} for k, v in donors.items()}
    b = join(edited_hybrid(tmp_path, parts=parts, body=body), tmp_path / "out", sliders="thickness")
    assert b.problems == {}
    out = bend(b)
    for p in out.pieces:
        assert np.isfinite(p.positions).all()
        np.testing.assert_allclose(p.weights.sum(1), 1, atol=1e-4)
    assert own_vertex_error(out, b) < 1e-3
    assert flipped_share(out, b) < 0.005
    low, high = (f(np.concatenate([p.positions for p in b.base_pieces]), axis=0) for f in (np.min, np.max))
    all_points = np.concatenate([p.positions for p in out.pieces])
    assert abs(all_points[:, 2].min() - low[2]) < 0.05       # stands on the same ground
    if "head" not in donors:
        typical, worst = own_head_error(out, b)
        assert typical < 0.001
        assert worst < 0.06             # joining itself reshapes the back of the head, by 4.5 cm here, to meet the new neck
    if "legs" in donors:
        for foot in ("def_l_foot_joint", "def_r_foot_joint"):
            assert abs(sole(out.pieces, b.base_skeleton, foot) - sole(b.base_pieces, b.base_skeleton, foot)) < 0.02
    assert holds_together(out.pieces, b)


# ---- faults the final review found, each on a hybrid that showed it ----

def made_of(folder, body, **parts):
    """The hybrid of these donors, or sliders, on this body: head="allosaurus/allosaurus" or legs=dict(thickness=150)."""
    full = lambda short: short if "/dinosaurs/" in short else LAND + short
    parts = {k: {"modelId": full(v), "name": k} if isinstance(v, str) else v for k, v in parts.items()}
    b = join(edited_hybrid(folder, parts=parts, body=full(body)), folder / "out", sliders="thickness")
    return b, bend(b)


def test_one_new_pair_of_legs_leaves_the_rest_alone(tmp_path):
    """New legs tilt the body, and joining then marks bones of every part as changed."""
    b, out = made_of(tmp_path, "dimetrodon/female/dimetrodon_female", legs="chasmosaurus/female/chasmosaurus_female")
    assert set(out.fit) == {"left leg", "right leg"}
    assert own_vertex_error(out, b) < 1e-3
    assert holds_together(out.pieces, b)


def test_own_head_is_turned_back_too(tmp_path):
    b, out = made_of(tmp_path, "acrocanthosaurus/female/acrocanthosaurus_female", neck="edmontosaurus/female/edmontosaurus_female")
    assert joint_error(out, b, "def_c_jaw_joint") < 1e-3         # this neck had tilted the head by 27 degrees
    assert own_head_error(out, b)[0] < 0.001


def test_thicker_own_legs_still_stand_on_the_ground(tmp_path):
    b, out = made_of(tmp_path, "ankylodocus/ankylodocus", legs=dict(thickness=150))
    for foot in ("def_l_rearFoot_joint", "def_r_rearFoot_joint"):
        assert abs(sole(out.pieces, b.base_skeleton, foot) - sole(b.base_pieces, b.base_skeleton, foot)) < 0.02


def test_thickness_of_a_new_leg_is_kept(tmp_path):
    wide = {}
    for thickness in (100, 150):
        (tmp_path / str(thickness)).mkdir()
        b, out = made_of(tmp_path / str(thickness), "ankylodocus/ankylodocus",
                         legs=dict(modelId=LAND + "dreadnoughtus/dreadnoughtus", name="legs", thickness=thickness))
        for where, pieces, skeleton in (("joined", b.pieces, b.skeleton), ("rig", out.pieces, b.base_skeleton)):
            foot = weight_of(pieces, subtree(skeleton, "def_l_rearFoot_joint")) > 0.6
            wide[where, thickness] = np.ptp(points_of(pieces)[foot, 0])
    grown = {where: wide[where, 150] / wide[where, 100] for where in ("joined", "rig")}
    assert grown["joined"] > 1.3 and grown["rig"] == pytest.approx(grown["joined"], abs=0.1)


def test_refused_head_stays_the_bodys_own(tmp_path):
    b, out = made_of(tmp_path, "carnotaurusjwe/carnotaurusjwe", head="vlaardvark/dinosaurs/land/aardvark/female/aardvark_female",
                     neck="cryolophosaurus/female/cryolophosaurus_female")
    assert "head" in b.problems
    lips = [i for i, n in enumerate(b.base_skeleton.names) if "_lip" in n]
    want = weight_of(b.base_pieces, lips).sum()
    assert want > 10 and weight_of(out.pieces, lips).sum() == pytest.approx(want, rel=0.05)


def test_wings_whose_feet_have_no_skin(tmp_path):
    b, out = made_of(tmp_path, "content0/dinosaurs/air/dimorphodon/female/dimorphodon_female",
                     arms="contentpdlc5/dinosaurs/air/barbaridactylus/female/barbaridactylus_female")
    assert b.problems == {} and all(np.isfinite(p.positions).all() for p in out.pieces)


def test_a_far_longer_neck_does_not_tear_the_head_and_is_reported(tmp_path, bent):
    b, out = made_of(tmp_path, "brachiosaurus/female/brachiosaurus_female", neck="chasmosaurus/female/chasmosaurus_female")
    assert own_head_error(out, b)[1] < 0.2                       # 8 cm of it is joining's reshaping; it was 3.4 m
    assert any("neck" in w.lower() for w in out.warnings)
    assert bent.warnings == []
