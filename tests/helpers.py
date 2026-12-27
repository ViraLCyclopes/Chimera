"""Measurements and small builders shared by the tests."""
import json
from pathlib import Path

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree

from core.check import flipped_share, stretch      # noqa: F401  used by the tests

ROOT = Path(__file__).resolve().parent.parent
FIXTURE = ROOT / "tests" / "fixtures" / "new_hybrid.hybrid.json"
P = "content0/dinosaurs/land/"


def edited_hybrid(folder, parts=None, body=None, pattern=True, **bodies):
    """A copy of the fixture with the body, some parts' donors, or the whole parts block replaced."""
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    if parts is not None:
        data["looks"]["parts"] = parts
    if body is not None:
        data["looks"]["body"] = {"modelId": body, "name": body.rsplit("/", 1)[-1]}
    if not pattern:
        data["looks"]["female"]["patternOff"] = True
    for part, model_id in bodies.items():
        data["looks"]["parts"][part] = {"modelId": model_id, "name": model_id.rsplit("/", 1)[-1]}
    path = Path(folder) / "edited.hybrid.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def weld(points, distance=1e-5):
    """One number per point; points closer than the distance share it."""
    pairs = cKDTree(points).query_pairs(distance, output_type="ndarray")
    graph = coo_matrix((np.ones(len(pairs)), (pairs[:, 0], pairs[:, 1])), shape=(len(points),) * 2)
    return connected_components(graph, directed=False)[1]


def joined(pieces):
    """Positions, seam values and triangles of all pieces as one mesh."""
    start = np.cumsum([0] + [len(p.positions) for p in pieces])
    return (np.concatenate([p.positions for p in pieces]), np.concatenate([p.seam for p in pieces]),
            np.concatenate([p.triangles + s for p, s in zip(pieces, start)]))


def open_edges(pieces):
    """Edges of the skin that only one triangle uses: (e,2) vertex numbers and the piece each belongs to."""
    points, seam, triangles = joined(pieces)
    group = weld(points)
    raw = triangles[:, [0, 1, 1, 2, 2, 0]].reshape(-1, 2)
    owner = np.repeat(np.arange(len(pieces)), [3 * len(p.triangles) for p in pieces])
    edges = np.sort(group[raw], axis=1)
    real = edges[:, 0] != edges[:, 1]
    _, first, uses = np.unique(edges[real], axis=0, return_index=True, return_counts=True)
    first = first[uses == 1]
    return raw[real][first], owner[real][first], seam


def uv_edges(pieces, raw, owner):
    uvs = np.concatenate([p.uvs for p in pieces]).round(5)
    return [(pieces[o].source, *sorted(map(tuple, uvs[e]))) for e, o in zip(raw, owner)]


def open_edges_near_seams(bundle, already_open):
    """How many open edges the joins added. already_open: the ones the donors' own models have."""
    skin = [p for p in bundle.pieces if p.is_skin]
    raw, owner, seam = open_edges(skin)
    near = (seam[raw] > 0).all(1)
    return sum(e not in already_open for e in uv_edges(skin, raw[near], owner[near]))


# ---- measuring a bent hybrid ----

def subtree(skeleton, root):
    """Numbers of a bone and everything below it."""
    inside = np.zeros(len(skeleton.names), bool)
    for i, (name, parent) in enumerate(zip(skeleton.names, skeleton.parents)):
        inside[i] = name == root or (parent >= 0 and inside[parent])
    return np.flatnonzero(inside)


def weight_of(pieces, bones):
    """Per vertex, how much weight lies on these bones."""
    return np.concatenate([(p.weights * np.isin(p.joints, bones)).sum(1) for p in pieces])


def points_of(pieces):
    return np.concatenate([p.positions for p in pieces])


def own_vertex_error(bent, thick):
    """Furthest any of the body's own skin, away from the joins, is from where the base has it."""
    base = [p for p in thick.base_pieces if p.is_skin]
    places, worst, tree = points_of(base), 0, cKDTree(np.concatenate([p.uvs for p in base]))
    for before, after in zip(thick.pieces, bent.pieces):
        if before.source or not before.is_skin:
            continue
        own = (before.seam == 0) & ~((before.weights > 0) & thick.skeleton.from_donor[before.joints]).any(1)
        near = tree.query_ball_point(before.uvs[own], 1e-6)       # mirrored skin shares UVs, so take the closest
        worst = max(worst, max(np.linalg.norm(places[n] - x, axis=1).min() for n, x in zip(near, after.positions[own])))
    return worst


def own_head_error(bent, thick):
    """How far the body's own head skin, away from the join, is from where the base has it: median and furthest."""
    heads = [weight_of(pieces, subtree(s, "def_c_head_joint")) > 0.9
             for pieces, s in ((bent.pieces, thick.base_skeleton), (thick.base_pieces, thick.base_skeleton))]
    own = np.concatenate([(p.source == 0) & (p.seam == 0) for p in bent.pieces])
    here, there = points_of(bent.pieces)[heads[0] & own], points_of(thick.base_pieces)[heads[1]]
    assert len(here) > 1000
    gap = cKDTree(there).query(here)[0]
    return np.median(gap), gap.max()


def joint_error(bent, thick, bone):
    s, base = thick.skeleton, thick.base_skeleton
    i = next(i for i, n in enumerate(s.names) if n == bone and s.from_donor[i])
    return np.linalg.norm((bent.transforms[i] @ [*s.heads()[i], 1])[:3] - base.heads()[base.names.index(bone)])


def sole(pieces, skeleton, foot):
    on = weight_of(pieces, subtree(skeleton, foot)) > 0.5
    return points_of(pieces)[on, 2].min()


def tail_tip(pieces, skeleton):
    on = weight_of(pieces, subtree(skeleton, "def_c_tail1_joint")) > 0.5
    return points_of(pieces)[on, 1].max()


def mouth_opening(pieces, skeleton, depth=0.12):
    """Angle at the jaw hinge between the lip edges at the front: lowest of the upper head, highest of the lower jaw. Degrees."""
    hinge = skeleton.heads()[skeleton.names.index("def_c_jaw_joint")]
    tongue = subtree(skeleton, "def_c_tongue1_joint")
    jaw = np.setdiff1d(subtree(skeleton, "def_c_jaw_joint"), tongue)
    head = np.setdiff1d(subtree(skeleton, "def_c_head_joint"), subtree(skeleton, "def_c_jaw_joint"))
    angles = []
    for bones, edge in ((head, np.argmin), (jaw, np.argmax)):
        points = points_of(pieces)[weight_of(pieces, bones) > 0.9] - hinge
        front = points[points[:, 1] < points[:, 1].min() * (1 - depth)]
        tip = front[edge(front[:, 2])]
        angles.append(np.degrees(np.arctan2(tip[2], -tip[1])))
    return angles[0] - angles[1]


def eye_fit(pieces, skeleton, side):
    """How far the eyelids sit from the middle of the eyeball, in eyeball radii."""
    ball = points_of(pieces)[weight_of(pieces, [skeleton.names.index(f"def_{side}_eye_joint")]) > 0.9]
    lids = points_of(pieces)[weight_of(pieces, [skeleton.names.index(f"def_{side}_eyelid{e}_joint") for e in ("Upr", "Lwr")]) > 0.9]
    middle = (ball.min(0) + ball.max(0)) / 2
    return np.linalg.norm(lids - middle, axis=1).mean() / np.median(np.linalg.norm(ball - middle, axis=1))


def normal_drift(bent, thick):
    """How much further the normals lean from the surface than they did before bending: 99th percentile, degrees."""
    def lean(pieces):
        points, _, triangles = joined(pieces)
        group = weld(joined(thick.pieces)[0])
        face = np.cross(points[triangles[:, 1]] - points[triangles[:, 0]], points[triangles[:, 2]] - points[triangles[:, 0]])
        surface = np.zeros((group.max() + 1, 3))
        for k in range(3):
            np.add.at(surface, group[triangles[:, k]], face)
        surface = surface[group]
        normals = np.concatenate([p.normals for p in pieces])
        cos = (surface * normals).sum(1) / np.maximum(np.linalg.norm(surface, axis=1) * np.linalg.norm(normals, axis=1), 1e-12)
        return np.degrees(np.arccos(np.clip(cos, -1, 1)))
    return np.percentile(lean(bent.pieces) - lean(thick.pieces), 99)
