"""Writes the joined hybrid, in rest pose and with its original textures, as .fbx and .blend."""
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import bpy
import scene
from core.bundle import load, load_pieces

job = json.loads(Path(sys.argv[-1]).read_text(encoding="utf-8"))
bundle = load(job["bundle"])
scene.empty_scene()
rig = scene.make_armature(job["name"] + " rig", bundle.skeleton)
materials = scene.make_materials(bundle.pieces, job["labels"], job["textures"], job["painted"], bundle.plain, job["coats"])
mesh = scene.make_mesh(job["name"], bundle.pieces, rig, materials, load_pieces(job["bent"]))

scene.write_fbx(job["fbx"])
bpy.context.preferences.filepaths.save_version = 0      # no .blend1 beside it
bpy.ops.wm.save_as_mainfile(filepath=job["blend"], relative_remap=True)
bpy.ops.file.make_paths_relative()
bpy.ops.wm.save_mainfile()
