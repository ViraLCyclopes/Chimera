"""Turns a hybrid into a model.

python chimera.py preview "<hybrid.json>" [--sex female|male] [--out <folder>]
    The hybrid exactly as it was put together, in its default pose, with every dinosaur's own UVs and textures.

python chimera.py rig "<hybrid.json>" [--sex female|male] [--out <folder>]
    The hybrid bent onto the body's own rig from the game, with pictures of it beside the preview.

python chimera.py combine "<folder of either export>" [--out <folder>]
    A copy of that export with one UV map, one material and one set of textures, scale layers included.
"""
import argparse
import json
import re
import shutil
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))     # a Python that is kept apart from others doesn't do this itself
from core import manifest, places                            # noqa: E402
from core.blender import BlenderError, run
from core.bend import bend
from core.bundle import JoinError, join, save_pieces
from core.combine import CombineError, Skin
from core.combine import combine as combine_skin
from core.gamefiles import GameFileError, TextureSet, extract, textures

ROOT = Path(__file__).resolve().parent


def preview(hybrid, out, sex):
    with tempfile.TemporaryDirectory(prefix="chimera_") as work, ThreadPoolExecutor(2) as pool:
        work = Path(work)
        bundle, on_rig = _joined(hybrid, sex, work, pool)
        name = safe_name(bundle.name)
        with _new_folder(Path(out) / name) as folder:
            sets, notes, painted = _dressed(bundle, folder, work / "game")
            save_pieces(work / "bent.npz", on_rig.result()[1].pieces)
            _blender("write_preview.py", work, {
                "bundle": str(bundle.folder), "bent": str(work / "bent.npz"), "name": name, **_look(bundle, sets, painted, folder),
                "fbx": str(folder / f"{name}.fbx"), "blend": str(folder / f"{name}.blend")})
            manifest.write(folder, "preview", bundle, _labels(bundle), sets, painted, on_rig.result()[1].pieces, f"{name}.blend", name)
            (folder / "report.txt").write_text(_report(bundle, notes), encoding="utf-8")
    return folder


def rig(hybrid, out, sex):
    with tempfile.TemporaryDirectory(prefix="chimera_") as work, ThreadPoolExecutor(3) as pool:
        work = Path(work)
        shown, on_rig = _joined(hybrid, sex, work, pool)
        model = pool.submit(extract, shown.sources[0], [".ms2"], work / "model")
        name = safe_name(shown.name)
        with _new_folder(Path(out) / f"{name} on {_labels(shown)[0]} rig") as folder:
            sets, notes, painted = _dressed(shown, folder, work / "game")
            plain, bent = on_rig.result()
            save_pieces(work / "bent.npz", bent.pieces)
            _blender("write_rig.py", work, {
                "name": name, "preview": str(shown.folder), "bent": str(work / "bent.npz"), **_look(shown, sets, painted, folder),
                "ms2": str(model.result() / "models.ms2"), "folder": str(folder)})
            manifest.write(folder, "rig", shown, _labels(shown), sets, painted, bent.pieces, f"{name} rig.blend", name)
            (folder / "report.txt").write_text(_rig_report(plain, bent, notes), encoding="utf-8")
            for warning in bent.warnings:
                print("Look at this:", warning)
    return folder


def combine(export, out=None):
    export = Path(export).resolve()
    about = manifest.read(export)
    if about["kind"] == "combined":
        raise manifest.ManifestError(f"{export} is already combined.")
    labels, blend = [s["label"] for s in about["sources"]], export / about["blend"]
    if not blend.is_file():
        raise manifest.ManifestError(f"{blend} is gone. It holds the model, so there is nothing to combine.")
    with tempfile.TemporaryDirectory(prefix="chimera_") as work:
        work = Path(work)
        _blender("read_export.py", work, {"blend": str(blend), "labels": labels, "out": str(work / "skin.npz")})
        with np.load(work / "skin.npz") as f:
            if "source" not in f or not len(f["source"]):
                raise manifest.ManifestError(f"No mesh in {blend} has one of the export's skin materials any more.")
            skin, other = Skin(f["uv"], f["place"], f["seam"], f["source"], float(f["half"]) if about["kind"] == "rig" else None), json.loads(str(f["other"]))
        with _new_folder((Path(out) if out else export.parent) / f"{export.name} combined") as folder:
            done = combine_skin(export, about, skin, folder / "textures")
            np.savez(work / "uv.npz", uv=done.uv)
            title, files = f"{blend.stem} combined", {k: folder / "textures" / f"{done.name}.{v}.png" for k, v in (
                ("diffuse", "pbasediffusetexture"), ("normal", "pbasenormaltexture_RG"), ("ao", "pbaseaotexture_R"))}
            _blender("write_combined.py", work, {
                "blend": str(blend), "export": str(export), "labels": labels, "uv": str(work / "uv.npz"), "name": about["name"], "folder": str(folder),
                "files": {k: str(p) if p.is_file() else None for k, p in files.items()},
                "original": str(folder / "textures" / "original colours" / files["diffuse"].name),
                "new_blend": str(folder / f"{title}.blend"), "fbx": str(folder / f"{title}.fbx") if about["kind"] == "preview" else None,
                "pictures": [str(work / "before.png"), str(work / "after.png")]})
            _above_each_other([work / "before.png", work / "after.png"], folder / "compare_colour.png")
            (folder / manifest.NAME).write_text(json.dumps({**about, "kind": "combined", "blend": f"{title}.blend"}, indent=1), encoding="utf-8")
            (folder / "report.txt").write_text(_combined_report(export, done.notes, other), encoding="utf-8")
    return folder


def _above_each_other(pictures, out):
    pictures = [Image.open(p).convert("RGB") for p in pictures]
    whole = Image.new("RGB", (pictures[0].width, sum(p.height for p in pictures)))
    y = 0
    for p in pictures:
        whole.paste(p, (0, y))
        y += p.height
    whole.save(out)


def _combined_report(export, notes, other):
    lines = [f"{export.name}, combined", "Not tested in the game. The export it was made from is unchanged.", "",
             "compare_colour.png: above before, below after. uv_map.png: the new map.",
             "textures: the hybrid's colours in the diffuse. The dinosaurs' own are in 'original colours', on the same UV map.", ""] + notes
    if other:
        lines += ["", "Not skin, so with a material and UVs of their own as before: " + ", ".join(f"{n} ({c} triangles)" for n, c in other.items())]
    return "\n".join(lines) + "\n"


def _joined(hybrid, sex, work, pool):
    """The hybrid as it was put together, and on its way: (without size and length sliders, that one on the rig)."""
    shown = join(hybrid, work / "shown", sex)

    def on_rig():
        plain = join(hybrid, work / "plain", sex, sliders="thickness")
        return plain, bend(plain)
    return shown, pool.submit(on_rig)


@contextmanager
def _new_folder(path):
    """A folder of our own beside whatever is there already, taken away again when something goes wrong."""
    folder = free_folder(path)
    folder.mkdir(parents=True)
    try:
        yield folder
    except BaseException:
        shutil.rmtree(folder)
        raise


def _dressed(bundle, folder, work):
    """Every source's textures and the hybrid's colours for it, copied to the folder. Also returns the notes for the report."""
    sets, notes = _textures(bundle, folder / "textures", work)
    keep = folder / "textures" / "painted"
    keep.mkdir(parents=True)
    painted = [bundle.folder / "painted" / f"{i}.png" for i in range(len(bundle.sources))]
    return sets, notes, [shutil.copy2(p, keep / f"{label}.png") if p.is_file() else None for p, label in zip(painted, _labels(bundle))]


def _look(bundle, sets, painted, folder):
    """What the materials are made of. The pictures of feathers and such are copied to the folder."""
    coats = []
    for coat in bundle.coats:
        keep = folder / "textures" / "not skin"
        keep.mkdir(exist_ok=True)
        name = safe_name(f"{_labels(bundle)[coat.source]} {coat.material}")
        copy = lambda file, kind: None if file is None else str(shutil.copy2(file, keep / f"{name} {kind}.png"))
        coats.append({"source": coat.source, "material": coat.material, "colour": copy(coat.colour, "colour"), "painted": copy(coat.painted, "in the hybrid's colour"),
                      "cards": copy(coat.cards, "cards")})
    return {"labels": _labels(bundle), "painted": [_text(p) for p in painted],
            "textures": [{k: _text(getattr(s, k)) for k in ("diffuse", "normal", "ao")} for s in sets],
            "coats": coats}


def _blender(script, work, job):
    path = work / "job.json"
    path.write_text(json.dumps(job), encoding="utf-8")
    return run(str(ROOT / "blender" / script), str(path))


def _rig_report(bundle, bent, texture_notes):
    lines = [f"{bundle.name} ({bundle.sex}), bent onto the rig of {_labels(bundle)[0]}",
             "Not tested in the game. The rig itself is unchanged.", ""]
    if bent.warnings:
        lines += ["Look at these first:"] + [f"    {w}" for w in bent.warnings] + [""]
    for part, fit in bent.fit.items():
        lines.append(f"{part.capitalize()}: {fit['scale']:.2f} times the size it was given")
        if fit["segments"]:
            lines.append("    length of each stretch between joints: " + ", ".join(f"{s:.2f}" for s in fit["segments"]))
        lines += ["    " + note for note in fit["notes"]]
    for part, why in bundle.problems.items():
        lines.append(f"{part.capitalize()}: the body's own. The change was not possible: {why}")
    ignored = [f"{part} {k} {what[k]}%" for part, what in bundle.parts.items() for k in ("size", "length") if what[k] != 100]
    if ignored:
        lines += ["", "Left out, because the rig sets the size: " + ", ".join(ignored)]
    if bent.folded:
        lines += ["", "Bones the rig does not have, or that its clips would move wrongly, and what moves their skin now:"]
        lines += [f"    {a} -> {b}" for a, b in sorted(bent.folded.items())]
    lines += ["", "Textures"] + texture_notes
    return "\n".join(lines) + "\n"


def _textures(bundle, out, work):
    """Every source's original textures, and a line about each for the report."""
    skins = [next((p.material for p in bundle.pieces if p.source == i and p.is_skin), "") for i in range(len(bundle.sources))]

    def one(i):
        model_id, label = bundle.sources[i], _labels(bundle)[i]
        try:
            found = textures(model_id, out / label, work / str(i), skins[i])
        except GameFileError as why:
            found = _imported(model_id, out / label)
            return found, f"{label}: only the imported colour, normal and AO. {why}"
        note = f"{label}: from the game ({found.came_from})"
        if found.came_from != model_id:
            note += ". It has none of its own there, so these are the other sex's"
        return found, note

    with ThreadPoolExecutor(3) as pool:
        done = list(pool.map(one, range(len(bundle.sources))))
    return [d[0] for d in done], [d[1] for d in done]


def _imported(model_id, out):
    models = places.imported(model_id)
    out.mkdir(parents=True, exist_ok=True)
    copies = {k: shutil.copy2(models / f"{k}.png", out) if (models / f"{k}.png").is_file() else None for k in ("diffuse", "normal", "ao")}
    if copies["diffuse"] is None:
        raise GameFileError(f"{model_id} has no colour texture, in the game or in the library.")
    return TextureSet(out, model_id, **copies)


def _labels(bundle):
    return [safe_name(re.sub(r"[^\w\- ]+", " ", label)).replace("  ", " ") for label in map(_single_spaces, bundle.labels)]


def _single_spaces(text):
    return re.sub(r"\s+", " ", re.sub(r"[^\w\-]+", " ", text)).strip()


def _report(bundle, texture_notes):
    lines = [f"{bundle.name} ({bundle.sex}), exactly as it was put together, in its default pose", "",
             f"Body: {_labels(bundle)[0]}"]
    for part, what in bundle.parts.items():
        text = _labels(bundle)[bundle.sources.index(what["from"])] if what["from"] in bundle.sources else "the body's own"
        if part in bundle.problems:
            text = f"the body's own. Not possible with {what['from'] or 'this change'}: {bundle.problems[part]}"
        changed = [f"{k} {what[k]}%" for k in ("size", "length", "thickness") if what[k] != 100]
        lines.append(f"{part.capitalize()}: {text}" + (f" ({', '.join(changed)})" if changed else ""))
    lines += ["", "Textures"] + texture_notes + ["textures/painted: the skins in the hybrid's colours. It is in every material as an unconnected image."]
    dressed = {(c.source, c.material) for c in bundle.coats}
    for text, has in (("Not skin, so with a material and pictures of their own, in 'textures/not skin': ", True), ("Not skin, and without pictures, so given a plain colour: ", False)):
        if names := {p.material for p in bundle.pieces if not p.is_skin and ((p.source, p.material) in dressed) == has}:
            lines += ["", text + ", ".join(sorted(names))]
    return "\n".join(lines) + "\n"


def _text(path):
    return None if path is None else str(path)


def safe_name(name):
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip().rstrip(". ") or "Hybrid"
    return "_" + name if re.fullmatch(r"(?i)con|prn|aux|nul|com\d|lpt\d", name) else name


def free_folder(path):
    """The path itself, or with (2), (3) and so on when it is taken."""
    path, n = Path(path), 2
    first = path
    while path.exists():
        path, n = first.with_name(f"{first.name} ({n})"), n + 1
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("what", choices=["preview", "rig", "combine"])
    parser.add_argument("source", type=Path, help="the .hybrid.json, or for combine the folder of an export")
    parser.add_argument("--sex", choices=["female", "male"], default="female")
    parser.add_argument("--out", type=Path, help="default: out, or for combine beside the export")
    args = parser.parse_args()
    try:
        if args.what == "combine":
            print("Written to", combine(args.source, args.out and args.out.resolve()))
        else:
            print("Written to", {"preview": preview, "rig": rig}[args.what](args.source, (args.out or ROOT / "out").resolve(), args.sex))
    except (JoinError, GameFileError, BlenderError, CombineError, manifest.ManifestError) as why:
        sys.exit(str(why))


if __name__ == "__main__":
    main()
