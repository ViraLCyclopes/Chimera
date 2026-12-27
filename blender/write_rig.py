"""Puts the bent hybrid on the base dinosaur's own rig, beside the preview, and takes the pictures."""
import json
import os
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import bpy
import numpy as np
import pictures
import scene
from core.bundle import load, load_pieces

job = json.loads(Path(sys.argv[-1]).read_text(encoding="utf-8"))
preview, bent = load(job["preview"]), load_pieces(job["bent"])
bones = preview.base_skeleton.names
folder = Path(job["folder"])

scene.empty_scene()
scene.cobra_addon()
directory, name = os.path.split(job["ms2"])
bpy.ops.import_scene.cobra_ms2(filepath=job["ms2"], directory=directory + os.sep, files=[{"name": name}])
rig = next((o for o in bpy.data.objects if o.type == "ARMATURE"
            and scene.game_names(o) == bones), None)
if rig is None:
    raise RuntimeError("The game's model has no rig with the same bones as the imported copy of the body. Import it again.")
for collection in bpy.data.collections:         # the game's own meshes stay in the file, out of sight
    if rig.name not in collection.objects:
        collection.hide_viewport = collection.hide_render = True

grey = scene.plain_materials([None], (178, 178, 178), "Grey")[0]
skins = scene.make_materials(bent, job["labels"], job["textures"], job["painted"], preview.plain, job["coats"])


def add(collection, title, pieces, on, materials=None):
    ob = scene.make_mesh(title, pieces, on, materials or (grey, [0] * len(pieces)), bent)
    home = bpy.data.collections.new(collection)
    bpy.context.scene.collection.children.link(home)
    for o in [ob] + ([on] if on is not rig else []):
        for c in o.users_collection:
            c.objects.unlink(o)
        home.objects.link(o)
    return ob


hybrid = add("Hybrid on base rig", job["name"], bent, rig, skins)
old_rig = scene.make_armature(job["name"] + " preview rig", preview.skeleton)
before = add("Preview", job["name"] + " preview", preview.pieces, old_rig)

places = {o: np.concatenate([p.positions for p in ps]) for o, ps in ((before, preview.pieces), (hybrid, bent))}
wide = max(np.ptp(p[:, 0]) for p in places.values())
old_rig.location.x = -2 * wide                  # beside each other in the file
bpy.context.preferences.filepaths.save_version = 0
bpy.ops.wm.save_as_mainfile(filepath=str(folder / f"{job['name']} rig.blend"), relative_remap=True)
bpy.ops.file.make_paths_relative()
bpy.ops.wm.save_mainfile()

bpy.context.view_layer.material_override = grey[0]      # the pictures are about the shape
pictures.studio()
rig.hide_render = old_rig.hide_render = True
for title, look, size in (("side", (-1, 0, 0), (2400, 520)), ("front", (0, 1, 0), (1400, 1000)), ("quarter", (-1, 0.9, -0.3), (2400, 900))):
    right = np.array(pictures.across(look))
    spans = [(p @ right).min() for p in places.values()], [(p @ right).max() for p in places.values()]
    shift = right * (spans[0][1] - spans[1][0] - 1.0)        # the preview's right end 1 m left of the hybrid's left end
    shift[2] = 0
    old_rig.location = shift
    pictures.shoot(folder / f"compare_{title}.png", look, np.concatenate([places[before] + shift, places[hybrid]]), size)

old_rig.location = (0, 0, 0)
before.hide_render = True
pictures.pose(rig)
bpy.context.view_layer.update()
me = hybrid.evaluated_get(bpy.context.evaluated_depsgraph_get()).to_mesh()
at = np.empty(len(me.vertices) * 3, np.float32)
me.vertices.foreach_get("co", at)
pictures.shoot(folder / "pose_test.png", (-1, 0.7, -0.2), at.reshape(-1, 3), (1800, 1100))
