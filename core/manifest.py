"""chimera.json: what an export says about itself, so that later steps can work on the folder alone."""
import json
from pathlib import Path

import numpy as np

NAME, VERSION = "chimera.json", 1


class ManifestError(Exception):
    pass


def write(folder, kind, bundle, labels, sets, painted, bent, blend, object_name):
    """kind: "preview" or "rig", or "combined" for what can not be combined again. bent: the pieces on the rig, whose sizes count for both."""
    folder = Path(folder)
    inside = lambda path: None if path is None else Path(path).relative_to(folder).as_posix()
    sources = [{"label": label, "model_id": model, "folder": inside(s.folder), "skin": s.diffuse.name.split(".")[0],
                "painted": inside(p), "radius": radius, "size": size}
               for label, model, s, p, (radius, size) in zip(labels, bundle.sources, sets, painted, sizes(bundle, bent))]
    (folder / NAME).write_text(json.dumps({"version": VERSION, "kind": kind, "name": bundle.name, "pattern": bundle.pattern, "blend": blend,
                                           "object": object_name, "sources": sources}, indent=1), encoding="utf-8")


def read(folder):
    path = Path(folder) / NAME
    if not Path(folder).is_dir():
        raise ManifestError(f"There is no folder {folder}.")
    if not path.is_file():
        raise ManifestError(f"{folder} is not an export this version can combine: it has no {NAME}. Export the hybrid again first.")
    about = json.loads(path.read_text(encoding="utf-8"))
    if about["version"] != VERSION:
        raise ManifestError(f"{path} was written by another version of this tool. Export the hybrid again first.")
    return about


def sizes(bundle, bent):
    """Per source: half the longest side of its own model, and how many times longer its skin is on the rig than there."""
    out = []
    for i, own in enumerate(bundle.own):
        places = np.concatenate([p.positions for p in own])
        before = _areas([p for p in own if p.is_skin])
        after = _areas([p for p in bent if p.is_skin and p.source == i], untouched=True)
        both = before.keys() & after.keys()
        ratio = sum(after[k] for k in both) / sum(before[k] for k in both) if both else 1.0
        out.append((float(np.ptp(places, axis=0).max() / 2), float(ratio ** 0.5)))
    return out


def _areas(pieces, untouched=False):
    """Mean area of the triangles at each place in the texture. untouched: leave out what a join reshaped."""
    total, count = {}, {}
    for p in pieces:
        corners = p.positions[p.triangles]
        area = np.linalg.norm(np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0]), axis=1) / 2
        use = (p.seam[p.triangles] == 0).all(1) if untouched else np.ones(len(area), bool)
        for uvs, a in zip(p.uvs[p.triangles[use]].round(5).tolist(), area[use]):
            key = tuple(sorted(map(tuple, uvs)))
            total[key], count[key] = total.get(key, 0) + a, count.get(key, 0) + 1
    return {k: total[k] / count[k] for k in total}
