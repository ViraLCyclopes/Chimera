"""Measures what bending did to the skin, and says in plain words when a result deserves a second look."""
import numpy as np

from .testpose import posed

SCALES = (0.4, 2.5)         # a part resized beyond these no longer looks like itself
AT_JOINS, FOLDED = 3.0, 0.01


def stretch(pieces, skeleton):
    """How many times longer the test pose makes the worst edge: (at the joins, elsewhere). Edges under 1 cm do not count."""
    points, seam = (np.concatenate([getattr(p, k) for p in pieces]) for k in ("positions", "seam"))
    start = np.cumsum([0] + [len(p.positions) for p in pieces])
    after = posed(pieces, skeleton)
    ends = np.concatenate([p.triangles + s for p, s in zip(pieces, start)])[:, [0, 1, 1, 2, 2, 0]].reshape(-1, 2)
    was, now = (np.linalg.norm(at[ends[:, 0]] - at[ends[:, 1]], axis=1) for at in (points, after))
    grown = np.where(was > 0.01, now / np.maximum(was, 1e-9), 1)
    at_join = (seam[ends] > 0).any(1)
    return grown[at_join].max(initial=1), grown[~at_join].max(initial=1)


def flipped_share(bent, joined):
    """Share of triangles facing away from their own vertex normals, that didn't before."""
    def against(p):
        a, b, c = (p.positions[p.triangles[:, k]] for k in range(3))
        return (np.cross(b - a, c - a) * p.normals[p.triangles].sum(1)).sum(1)
    turned = [(against(x) > 0) & (against(y) < 0) for x, y in zip(joined.pieces, bent.pieces)]
    return np.concatenate(turned).mean()


def warnings(bundle, bent):
    lines = [f"{part.capitalize()}: resized {fit['scale']:.2f} times to fit the rig. That far, its shape suffers."
             for part, fit in bent.fit.items() if not SCALES[0] <= fit["scale"] <= SCALES[1]]
    folded = flipped_share(bent, bundle)
    if folded > FOLDED:
        lines.append(f"{100 * folded:.1f}% of the skin folds over itself.")
    at_joins, elsewhere = stretch(bent.pieces, bundle.base_skeleton)
    usual = max(stretch(bundle.base_pieces, bundle.base_skeleton)[1], AT_JOINS)
    if at_joins > AT_JOINS:
        lines.append(f"In the test pose the skin at a join stretches {at_joins:.1f} times. See pose_test.png.")
    if elsewhere > usual * 1.05:
        lines.append(f"In the test pose the skin stretches {elsewhere:.1f} times somewhere, the body's own only {usual:.1f}. See pose_test.png.")
    return lines
