"""One dinosaur of the game as a folder of the library: its finest model, its skeleton and the pictures of its skin.

Needs cobra-tools started (core/cobra.py). The game's files are copied first and never opened themselves.
"""
import json
import re
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

from core import coats
from core.archive import unpack
from core.glb import write_glb

SKIN_FILES = {"diffuse": r"\.pbasediffusetexture$", "normal": r"\.pbasenormaltexture$", "ao": r"\.pbaseaotexture$", "pattern": r"\.u_basepatternmap$"}


def convert(files, other_sex, out, work):
    """files: the archive's, and those of the other sex or None. out: an empty folder. Returns the names of the pictures."""
    own = unpack(files, Path(work) / "own", lambda name: name.endswith(".ms2") or _is_skin_file(name))
    pieces, bones = read_model(sorted(own.glob("*.ms2")), next(Path(f).stem for f in files if f.lower().endswith(".ovl")))
    (out / "skeleton.json").write_text(json.dumps({"joints": _joints(bones)}), encoding="utf-8")
    skin = next(p["material"] for p in pieces if p["skin"])
    pictures = _pictures(own, skin, out)
    if not pictures and other_sex:
        pictures = _pictures(unpack(other_sex, Path(work) / "other", _is_skin_file), skin, out)
    if not pictures:
        raise ValueError("no skin texture found")
    pictures += coats.pictures({p["material"] for p in pieces if not p["skin"]}, [f for f in (files, other_sex) if f], out, work)
    for p in pieces:
        if f"{p['material'].lower()}.cards.png" not in pictures:
            p.pop("cards", None)
    write_glb(out / "body.glb", pieces)
    return pictures


def _is_skin_file(name):
    return name.endswith(".tex") and any(re.search(ending, name[:-4], re.IGNORECASE) for ending in SKIN_FILES.values())


def skeleton(ms2_files, name):
    """The joints of a dinosaur's body, for its animations."""
    return _joints(_body(ms2_files, name, read_editable=False).bone_info)


def _body(ms2_files, name, **how):
    """The model of the body among those in an archive, which may also hold airlift straps."""
    from generated.formats.ms2 import Ms2File
    models = []
    for path in ms2_files:
        ms2 = Ms2File()
        ms2.load(str(path), **how)
        models += [m for m in ms2.model_infos if "airliftstraps" not in m.name.lower() and m.model.lods]
    if not models:
        raise ValueError("no body model in this archive")
    model = next((m for m in models if m.name.lower() == name.lower()), models[0])
    if getattr(model, "bone_info", None) is None:
        raise ValueError("the body has no skeleton")
    return model


def read_model(ms2_files, name):
    """The pieces of the body's finest level, and the bones. Fur layers are left out."""
    model = _body(ms2_files, name, read_editable=True)
    pieces = [_piece(ob) for ob in model.model.lods[0].objects if not _is_fur_layer(ob)]
    if not pieces:
        raise ValueError("the body has no visible pieces")
    skin = max(pieces, key=lambda p: len(p["triangles"]))["material"]
    for p in pieces:
        p["skin"] = p["material"] == skin
    return pieces, model.bone_info


def _is_fur_layer(ob):
    chunks = getattr(ob.mesh, "tri_chunks", None)
    shell = chunks is not None and len(chunks) and chunks[0].shell_index
    return bool(shell or re.search(r"_(fur_)?(fin|shell)", ob.material.name, re.IGNORECASE))


def _piece(ob):
    mesh = ob.mesh
    joints, weights = _influences(mesh)
    piece = {"material": ob.material.name, "positions": np.array(mesh.vertices, np.float32), "normals": np.array(mesh.normals, np.float32),
             "uvs": np.array(mesh.uvs[:, 0], np.float32), "triangles": np.array(mesh.tris, np.uint32).reshape(-1), "joints": joints, "weights": weights}
    if mesh.uvs.shape[1] > 1:
        piece["cards"] = np.array(mesh.uvs[:, 1], np.float32)
    return piece


def _influences(mesh):
    """The four strongest joints of every point, and their weights with a sum of 1. A point without any follows its first joint."""
    joints, weights = np.array(mesh.bone_indices, np.int64), np.array(mesh.bone_weights, np.float32)
    weights[(joints < 0) | ~np.isfinite(weights) | (weights < 0)] = 0
    strongest = np.argsort(-weights, axis=1, kind="stable")[:, :4]
    joints, weights = np.take_along_axis(joints, strongest, 1), np.take_along_axis(weights, strongest, 1)
    missing = ((0, 0), (0, 4 - joints.shape[1]))
    joints, weights = np.pad(joints, missing), np.pad(weights, missing)
    free = weights.sum(1) <= 0
    weights[free, 0] = 1
    joints[free, 0] = np.maximum(joints[free, 0], 0)
    joints[weights == 0] = 0
    return joints.astype(np.uint16), weights / weights.sum(1, keepdims=True)


def _joints(bones):
    return [{"name": str(b.name), "parent": int(parent) if parent < len(bones.bones) else -1,
             "rotation": [float(b.rot.x), float(b.rot.y), float(b.rot.z), float(b.rot.w)], "position": [float(b.loc.x), float(b.loc.y), float(b.loc.z)]}
            for b, parent in zip(bones.bones, bones.parents)]


def _pictures(textures, skin, out):
    """Write the skin's pictures and the two masks that colours are painted with. Returns their names; none if there is no skin."""
    def find(kind):
        ending = SKIN_FILES[kind][:-1] + r"(_RGB?|_RG|_R)?\.png$"
        found = [f for f in sorted(textures.glob("*.png")) if re.search(ending, f.name, re.IGNORECASE)]
        return next((f for f in found if f.name.lower().startswith(skin.lower())), found[0] if found else None)

    found = {kind: find(kind) for kind in SKIN_FILES}
    if found["diffuse"] is None:
        return []
    diffuse = Image.open(found["diffuse"]).convert("RGB")
    made = {"diffuse": diffuse, "accent": pale_areas(diffuse)}
    if found["normal"]:
        made["normal"] = Image.open(found["normal"]).convert("RGB")
    if found["ao"]:
        made["ao"] = Image.open(found["ao"]).convert("L")
    if found["pattern"]:
        made["pattern"] = markings(Image.open(found["pattern"]).convert("L"))
    made = {f"{name}.png": picture for name, picture in made.items() if picture is not None}
    for name, picture in made.items():
        picture.save(out / name)
    return list(made)


def markings(pattern):
    """The game's pattern map is an even grey, with the markings darker or lighter. This is how far each pixel is from that grey, or None without markings."""
    levels = np.array(pattern)
    plain = int(np.bincount(levels.reshape(-1), minlength=256).argmax())
    distance = np.abs(levels.astype(np.int16) - plain)
    marked = distance[distance > 8]
    if marked.size < levels.size * 0.002:
        return None
    full = max(float(np.percentile(marked, 95)), 1.0)
    return Image.fromarray((np.clip(distance / full, 0, 1) * 255).round().astype(np.uint8))


def pale_areas(diffuse):
    """Where the skin is clearly paler than the rest, such as the belly, or None for an even skin."""
    grey = diffuse.convert("L").filter(ImageFilter.GaussianBlur(max(diffuse.width / 96, 1)))
    light = np.array(grey, np.float32)
    middle, pale = np.percentile(light, 50), np.percentile(light, 92)
    if pale - middle < 12:
        return None
    t = np.clip((light - (middle + (pale - middle) * 0.35)) / ((pale - middle) * 0.5), 0, 1)
    return Image.fromarray((t * t * (3 - 2 * t) * 255).round().astype(np.uint8))
