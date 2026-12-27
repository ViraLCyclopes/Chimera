"""Reading a dinosaur's own files out of the game. The game folder is only ever copied from."""
import json
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from core import cobra, places
from core.archive import family


class GameFileError(Exception):
    pass


@dataclass
class TextureSet:
    folder: Path
    came_from: str           # model id of the archive the textures were in
    diffuse: Path
    normal: Path | None
    ao: Path | None


def extract(model_id, types, work):
    """Extract files of these types from a dinosaur's archive, by way of a copy. Returns their folder."""
    archive = _original(model_id)
    copy, out = Path(work) / archive.stem / "copy", Path(work) / archive.stem / "out"
    if not copy.exists():
        copy.mkdir(parents=True)
        for f in archive.parent.iterdir():      # the .aux and .ovs files beside it are needed too
            if f.is_file():
                shutil.copy2(f, copy)
    cobra.check()
    command = [sys.executable, "-E", "-s", "ovl_tool_cmd.py", "extract", str(copy / archive.name), "-o", str(out),
               "-g", "Jurassic World Evolution 3"]
    for t in types:
        command += ["--type", t]
    done = subprocess.run(command, cwd=places.cobra(), capture_output=True, text=True, encoding="utf-8", errors="replace")
    log = done.stdout + done.stderr
    errors = [line for line in log.splitlines() if line.startswith(("ERROR", "CRITICAL"))]
    if done.returncode or errors:               # it reports success even when files failed
        raise GameFileError(f"cobra-tools could not read {model_id}:\n" + "\n".join(errors or log.splitlines()[-10:]))
    out.mkdir(exist_ok=True)
    return out


def _original(model_id):
    """The archive a dinosaur was imported from. If a mod has replaced it in the game since, a copy from the folder of originals."""
    archive = (places.game_data() / model_id).with_suffix(".ovl")
    if not archive.is_file():
        raise GameFileError(f"The game has no archive for {model_id}.")
    entry = places.imported(model_id) / "entry.json"
    imported = json.loads(entry.read_text(encoding="utf-8")) if entry.is_file() else {}
    if imported.get("sourceSize") in (None, _size(archive)):
        return archive
    kept = places.setting("originals")
    for copy in Path(kept).rglob(archive.name) if kept else ():
        if _size(copy) == imported["sourceSize"]:
            return copy
    raise GameFileError(f"The game's {imported['displayName']} is no longer the one that was imported. If a mod replaced it, put the original back "
                        "or choose a folder of originals that has it in Chimera's settings. If the game was updated, import it again.")


def _size(archive):
    """Of the archive with the files that belong to it, counted as the import does."""
    return sum(f.stat().st_size for f in family(archive))


def textures(model_id, out, work, material=""):
    """Copy every body texture of a dinosaur to a folder, as .tex and PNG, with its scale layers and material settings.
    material: its skin's name, if known."""
    for source in (model_id, other_sex(model_id)):
        if source is None or (source != model_id and not (places.game_data() / source).with_suffix(".ovl").is_file()):
            continue
        found = extract(source, [".tex", ".fgm", ".dinosaurmateriallayers"], work)
        diffuse = _pick(found, "pbasediffusetexture.png", material)
        if diffuse is None:
            continue
        out = Path(out)
        out.mkdir(parents=True, exist_ok=True)
        for f in found.iterdir():
            if f.suffix in (".tex", ".png", ".fgm", ".dinosaurmateriallayers"):
                shutil.copy2(f, out)
        skin = diffuse.name.split(".")[0]
        normal, ao = (out / f"{skin}.{kind}.png" for kind in ("pbasenormaltexture_RG", "pbaseaotexture_R"))
        return TextureSet(out, source, out / diffuse.name, normal if normal.is_file() else None, ao if ao.is_file() else None)
    raise GameFileError(f"The game's archive for {model_id} has no body texture.")


def _pick(folder, ending, material):
    names = sorted(folder.glob("*." + ending), key=lambda f: (f.name.split(".")[0] != material.lower(), len(f.name), f.name))
    return names[0] if names else None


def other_sex(model_id):
    for a, b in (("female", "male"), ("male", "female")):
        folder, _, name = model_id.rpartition("/")
        if folder.endswith("/" + a) and name.endswith("_" + a):
            return f"{folder[:-len(a)]}{b}/{name[:-len(a)]}{b}"
    return None
