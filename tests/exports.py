"""Exports made for the tests, combined, and what Blender finds in them."""
import hashlib
import json
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from PIL import Image

from chimera import ROOT
from core.blender import run


def chimera(*args):
    return subprocess.run([sys.executable, str(ROOT / "chimera.py"), *map(str, args)], capture_output=True, text=True, encoding="utf-8", errors="replace")


def contents(folder):
    return {f.relative_to(folder).as_posix(): hashlib.sha256(f.read_bytes()).hexdigest() for f in folder.rglob("*") if f.is_file()}


def make(out, hybrid, edited=False):
    """{"preview", "rig" and maybe "edited", a preview changed by hand: (the export, that one combined)}"""
    def exported(kind):
        done = chimera(kind, hybrid, "--out", out / kind)
        assert done.returncode == 0, done.stdout + done.stderr
        return next((out / kind).iterdir())

    def combined(folder):
        before = contents(folder)
        done = chimera("combine", folder)
        assert done.returncode == 0, done.stdout + done.stderr
        assert contents(folder) == before                        # an export is never changed
        return folder.with_name(folder.name + " combined")

    with ThreadPoolExecutor(3) as pool:
        folders = dict(zip(("preview", "rig"), pool.map(exported, ("preview", "rig"))))
        if edited:
            folders["edited"] = out / "edited" / folders["preview"].name
            shutil.copytree(folders["preview"], folders["edited"])
            run(str(ROOT / "tests/in_blender/edit_by_hand.py"), str(next(folders["edited"].glob("*.blend"))))
        return dict(zip(folders, zip(folders.values(), pool.map(combined, folders.values()))))


def dump(files, out):
    """files: {key: .blend or .fbx}. Returns {key: (what is in it, arrays by mesh)}."""
    wanted = {key: out / f"{i}.npz" for i, key in enumerate(files)}
    job = [[str(files[key]), str(path)] for key, path in wanted.items()]
    halves = [out / "a.json", out / "b.json"]
    for path, half in zip(halves, (job[::2], job[1::2])):
        path.write_text(json.dumps(half), encoding="utf-8")
    with ThreadPoolExecutor(2) as pool:
        list(pool.map(lambda p: run(str(ROOT / "tests/in_blender/dump_skin.py"), str(p)), halves))
    found = {}
    for key, path in wanted.items():
        with np.load(path) as f:
            found[key] = json.loads(str(f["about"])), {k: f[k] for k in f.files if k != "about"}
    return found


def blends(made):
    return {(name, when): next(folder.glob("*.blend")) for name, both in made.items() for when, folder in zip(("before", "after"), both)}


def skin(dump):
    """The hybrid's own meshes as one: {"uv", "co", ...} per triangle, and the label of each triangle's source."""
    about, arrays = dump
    names = [n for n, m in about["meshes"].items() if any(m["sources"])]
    label = np.concatenate([np.array([s or m for s, m in zip(about["meshes"][n]["sources"], about["meshes"][n]["materials"])], object)[arrays[n + "|slot"]] for n in names])
    kinds = ["uv", "co", "seam", "on_rig"] + ["cards"] * all(f"{n}|cards" in arrays for n in names)
    return {k: np.concatenate([arrays[f"{n}|{k}"] for n in names]) for k in kinds}, label.astype(str), names


def picture(path):
    a = np.asarray(Image.open(path))
    return a.reshape(*a.shape[:2], -1)
