"""Writes core/swatches.json: what each of the game's scale swatches looks like, in numbers. Only needed again when a game
update adds swatches. Usage: python tools/measure_swatches.py [folder with an extracted SwatchLibrary]"""
import json
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from core.gamefiles import extract

LIBRARY = "content0/dinosaurs/shared/swatchlibrary/swatchlibrary"
OUT = Path(__file__).resolve().parent.parent / "core" / "swatches.json"


def measure(folder):
    found = {}
    for f in sorted(folder.glob("*.fgm")):
        root = ET.parse(f).getroot()
        if root.get("shader_name") != "DinosaurLayered_Swatch_Opaque":
            continue
        slices = {}
        for t in root.findall("./textures/textureinfo"):
            index, file = t.find("./value/texindex"), t.findtext("dependency_name")
            if index is not None and file:
                slices[t.get("name")] = f"{file.strip()[:-4]}_[{int(index.get('array_index')):02d}]"
        colour = next(float(a.findtext("value").split()[0]) for a in root.findall("./attributes/attribinfo")
                      if a.get("name") == "pGlobalColouringWeight")
        image = Image.open(folder / (slices["pHeightTexture"] + ".png")).convert("L")
        height = (np.asarray(image, float) - 128) / 127
        small = np.asarray(image.resize((512, 512), Image.BOX), float)
        down, right = (np.roll(small, -1, a) - np.roll(small, 1, a) for a in (0, 1))
        diffuse = np.asarray(Image.open(folder / (slices["pDiffuseTexture"] + ".png")).convert("RGB"), float) / 255
        packed = np.asarray(Image.open(folder / (slices["pPackedTexture"] + "_RGB.png")).convert("RGB"), float) / 255
        side = height.shape[0]
        power = np.abs(np.fft.fft2(height - height.mean())) ** 2
        waves = np.hypot(*np.meshgrid(np.fft.fftfreq(side, 1 / side), np.fft.fftfreq(side, 1 / side)))
        slope = np.hypot(np.roll(height, -1, 0) - np.roll(height, 1, 0), np.roll(height, -1, 1) - np.roll(height, 1, 1)) * side / 2
        found[f.stem.lower()] = {
            "grain": round(float(power.sum() / (power * waves).sum()), 4),      # size of its pattern, as a part of one tile
            "slope": round(float(np.sqrt((slope ** 2).mean())), 3),             # how steep its relief is
            "lines": round(float(np.hypot((right ** 2 - down ** 2).mean(), 2 * (right * down).mean())
                                 / (right ** 2 + down ** 2).mean()), 3),        # 0 round scales, 1 wrinkles that all run one way
            "light": round(float((diffuse @ [0.2126, 0.7152, 0.0722]).mean()), 3),
            "rough": round(float(packed[..., 0].mean()), 3), "colour": colour}
    return found


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="chimera_") as work:
        folder = Path(sys.argv[1]) if len(sys.argv) > 1 else extract(LIBRARY, [".tex", ".fgm"], work)
        found = measure(folder)
    OUT.write_text("{\n" + ",\n".join(f' "{k}": {json.dumps(v)}' for k, v in found.items()) + "\n}\n", encoding="utf-8")
    print(len(found), "swatches written to", OUT)
