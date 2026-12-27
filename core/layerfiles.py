"""The game's own files for the 16 layers: the list (.dinosaurmateriallayers), the settings per layer (.fgm), and what has to change
with them in the body's material and skins. Each starts as a copy of the game's file, so only the numbers named here differ.

A layer keeps the look it had on its own dinosaur. By the game's shader (copy in the JWE3 Variant Editor):
- put on from the sides, it repeats pUVTile times per half length of the whole model; else per step in the UV map
- heights are pHeightScale / the larger pUVTile, and pHeightOffset / 100, both times the body's pLayered_HeightScale
- its slope is the height's, times half the length of the whole model"""
import re
import shutil
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

from core.layers import SLOTS, Body, read_list

OWN_COLOURS = ("u_enableRemapIndex", "u_enableGlobalColourWeight", "u_enableBaseColourSaturation", "u_enableBaseColourContrast")
TEXTURES = {"pLayered_BlendWeights": "playered_blendweights", "pLayered_WarpOffset": "playered_warpoffset", "pBaseAOTexture": "pbaseaotexture",
            "pBaseNormalTexture": "pbasenormaltexture"}


@dataclass
class Source:
    label: str
    folder: Path
    skin: str
    body: Body
    reach: float            # half the length its own model has at the size its skin has here
    scale: float            # new UV length / old


def write(out, sources, choice, half, made):
    """sources: the body first. half: half the longest side of the finished model. made: kinds of texture there are now.
    Returns what to tell about it."""
    out, base = Path(out), sources[0]
    path, rows = read_list(base.folder, base.skin)
    if path is None or not base.body.layers:
        return [f"{base.label} has no layer files, so none were made for the hybrid."]
    names, own = _names(path, rows), {f.stem.lower(): f for f in base.folder.glob("*.fgm")}
    out.mkdir(parents=True)

    tree = ET.parse(path)
    list_ = tree.getroot().find("layers")
    list_[:] = []
    for n in range(SLOTS):
        node = ET.SubElement(list_, "layer", increment_channel="1")
        settings, target = None, out / f"{names[n].lower()}.fgm"
        if choice.slots[n] is not None:
            s, i = choice.slots[n]
            layer = sources[s].body.layers[i]
            ET.SubElement(node, "texture_fgm_name").text = layer.name
            settings = sources[s].folder / f"{layer.transform.lower()}.fgm"
            _save(_fitted(settings, sources[s], base.body, layer.projected, half), target)
        else:                                                   # a place without a layer still has its mask and its file
            shutil.copy2(own.get(names[n].lower()) or next(sources[0].folder / f"{x.transform.lower()}.fgm" for x in base.body.layers), target)
        ET.SubElement(node, "transform_fgm_name").text = names[n]
    tree.getroot().set("layer_count", str(SLOTS))
    ET.indent(tree, "\t")
    _save(tree, out / path.name)

    material = _material(base.folder / f"{base.skin}.fgm", base.skin, made)
    if material is not None:
        _save(material, out / f"{base.skin}.fgm")
    taken = [n + 1 for n, slot in enumerate(choice.slots) if slot is not None and slot[0]]
    skins = _skins(base.folder, taken)
    if skins:
        (out / "skins").mkdir()
        for name, skin in skins.items():
            _save(skin, out / "skins" / name)

    lines = ["Layer files for the game, in 'layer files': the list and the settings of all 16 layers.",
             f"    Made for a model {2 * half:.2f} m on its longest side, as this one is. If yours ends up another size, the scales grow with it."]
    if material is not None:
        lines.append(f"    {base.skin}.fgm is the body's material, with room for all 16 layers.")
    if skins:
        lines.append(f"    skins: {len(skins)} skins of the body, which set colours for layers {', '.join(map(str, taken))}. Those are other dinosaurs' now "
                     "and use their own.")
    new = [f"{n.lower()}.fgm" for n in names if n.lower() not in own]
    if new:
        lines.append("    Not in the body's own archive yet, so add these instead of replacing: " + ", ".join(new))
    return lines


def _names(path, rows):
    """What the 16 settings files are called: as on the body where that is clear, else in the same style."""
    given = [transform for _, _, transform in rows][:SLOTS] + [""] * (SLOTS - len(rows))
    stem = next((m[1] for g in given if (m := re.fullmatch(r"(.*_)\d+", g))), re.sub(r"_?layers$", "", path.name.split(".")[0], flags=re.I) + "_Layer_")
    count = lambda g: sum(g.lower() == other.lower() for other in given)
    names = [g if g and count(g) == 1 else "" for g in given]
    for n in range(SLOTS):
        if not names[n]:
            name = f"{stem}{n + 1:02d}"
            while name.lower() in {x.lower() for x in names}:
                name += "b"
            names[n] = name
    return names


def _fitted(path, source, base, projected, half):
    grown = half / source.reach
    strength = source.body.height_scale / base.height_scale
    tile, scale = (grown, strength) if projected else (1 / source.scale, strength / (grown * source.scale))
    tree = ET.parse(path)
    for key, times in {"pUVTile": tile, "pHeightScale": scale, "pHeightOffset": strength / grown, "pHeightBlendScaleA": grown, "pHeightBlendScaleB": grown}.items():
        node = _value(tree, key)
        if node is not None:
            node.text = " ".join(f"{float(v) * times:.7g}" for v in node.text.split())
    return tree


def _material(path, skin, made):
    """The body's material if it has to change, else None."""
    if not path.is_file():
        return None
    tree, changed = ET.parse(path), False
    wanted = {"pLayered_LayerCount": SLOTS, "pLayered_BlendWeightBatchCount": SLOTS // 4}
    if TEXTURES["pLayered_WarpOffset"] in made:
        wanted["pLayered_EnableWarp"] = 1
    for key, number in wanted.items():
        node = _value(tree, key)
        if node is not None and float(node.text) != number:
            node.text, changed = str(number), True
    for node in tree.getroot().iter("textureinfo"):
        kind = TEXTURES.get(node.get("name"))
        if kind in made and not (node.findtext("dependency_name") or "").strip():      # a plain colour until now
            node.set("dtype", "FgmDtype.TEXTURE")
            node[:] = []
            ET.SubElement(ET.SubElement(node, "value"), "texindex", array_index="0")
            ET.SubElement(node, "dependency_name").text = f"{skin}.{kind}.tex"
            changed = True
    ET.indent(tree, "\t")
    return tree if changed else None


def _skins(folder, taken):
    """The body's skins that set colours for these layer numbers, with that switched off."""
    found = {}
    for path in sorted(folder.glob("*variant*.fgm")):
        tree, changed = ET.parse(path), False
        for n in taken:
            for key in OWN_COLOURS:
                node = _value(tree, f"{key}{n}")
                if node is not None and node.text.strip() not in ("0", "False"):
                    node.text, changed = "0", True
        if changed:
            found[path.name] = tree
    return found


def _value(tree, name):
    return next((a.find("value") for a in tree.getroot().iter("attribinfo") if a.get("name") == name), None)


def _save(tree, path):
    path.write_text(ET.tostring(tree.getroot(), encoding="unicode") + "\n", encoding="utf-8", newline="\n")
