"""How feathers, quills and whatever else is not skin look, as pictures for the library.

A feather is a strip of points with two sets of UVs. One lies on the dinosaur's own picture and gives its colour. The other lies on the cards:
pictures of single feathers, shared by all dinosaurs, that give the strip its shape and shades.
"""
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
from PIL import Image

from core import places
from core.archive import family, unpack

SHARED = "Content0/Shared/Materials/SharedMaterials/DinosaurFur/DinosaurFur.ovl"
COLOURS = ("pDinosaurFeathers_BaseDiffuseTexture", "pBaseDiffuseTexture", "pBaseColourTexture")
CARD_SHADES, CARD_SHAPES = "pFeathers_BaseColourTexture", "pFeathers_AOHeightOpacityTransmission_PackedTexture"
UNCHANGED = 188         # the shade that leaves a colour as it is: one half, as pictures store it


def pictures(materials, archives, out, work):
    """Writes <material>.colour.png, and <material>.cards.png if it has cards. archives: where to look for a material, the likeliest first.
    Returns the names of the pictures. A material without any keeps a plain colour."""
    made, missing = [], {m.lower() for m in materials}
    for number, files in enumerate(archives):
        if not missing:
            break
        found = unpack(files, Path(work) / f"coats{number}", _wanted(missing))
        for material in sorted(m for m in missing if (found / f"{m}.fgm").is_file()):
            missing.remove(material)
            textures, solid = _settings(found / f"{material}.fgm")
            colour = next((c for c in (_colour(found, textures[k]) for k in COLOURS if textures.get(k)) if c), None)
            if colour is None:
                continue
            made.append(f"{material}.colour.png")
            colour.save(out / made[-1])
            if textures.get(CARD_SHAPES):
                made.append(f"{material}.cards.png")
                _cards(textures, solid, [found, _shared([textures[CARD_SHAPES], textures.get(CARD_SHADES)], Path(work) / f"shared_{material}")]).save(out / made[-1])
    return made


def _wanted(materials):
    """What belongs to these materials, and the skin's colour, which some use as well."""
    return lambda name: name.lower().split(".")[0] in materials or name.lower().endswith(".pbasediffusetexture.tex") and "_variantset" not in name.lower()


def _settings(file):
    """The textures a material names, without .tex, and from which opacity on it is solid."""
    root = ET.parse(file).getroot()
    textures = {t.get("name"): (t.findtext("dependency_name") or "").strip().lower().removesuffix(".tex") for t in root.iter("textureinfo")}
    solid = next((float(a.findtext("value")) for a in root.iter("attribinfo") if a.get("name") == "pAlphaTestRef"), 0)
    return textures, solid


def _shared(names, work):
    """Unpacks these of the cards all dinosaurs share. A material names most of them by their number only."""
    from modules.formats.shared import djb2
    names = [n for n in names if n]

    def wanted(name):
        name = name.lower().removesuffix(".tex")
        return name in names or f"unknownhash_{djb2(name)}" in names

    found = unpack(family(places.game_data() / SHARED), work, lambda name: name.lower().endswith(".tex") and wanted(name))
    for picture in list(found.glob("*.png")):
        name, _, channels = picture.stem.lower().rpartition("_")
        stem, channels = (name, "_" + channels) if channels in ("r", "g", "b", "a", "rgb", "rg") else (picture.stem.lower(), "")
        picture.rename(found / f"unknownhash_{djb2(stem)}{channels}.png" if f"unknownhash_{djb2(stem)}" in names else picture)
    return found


def _cards(textures, solid, folders):
    """The shades of the cards, with how solid they are as the picture's opacity."""
    opacity = next(Image.open(f) for f in (folder / f"{textures[CARD_SHAPES]}_B.png" for folder in folders) if f.is_file())
    values = np.array(opacity.convert("L"), np.float32) / 255
    # The game fades a card in between a third of this limit and the limit itself.
    alpha = np.ones_like(values) if solid <= 0 else np.clip((values - solid / 3) / (solid * 2 / 3), 0, 1)
    shades = next((c for c in (_colour(folder, textures[CARD_SHADES]) for folder in folders) if c), None) if textures.get(CARD_SHADES) else None
    picture = shades.resize(opacity.size) if shades else Image.new("RGB", opacity.size, (UNCHANGED,) * 3)
    picture.putalpha(Image.fromarray((alpha * 255).round().astype(np.uint8)))
    return picture


def _colour(folder, name):
    file = next((f for f in (folder / f"{name}.png", folder / f"{name}_RGB.png") if f.is_file()), None)
    return Image.open(file).convert("RGB") if file else None
