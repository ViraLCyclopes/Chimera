"""Gives a copy of an export its new UVs and one skin material. Everything else in the file stays as it is."""
import json
import shutil
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import bpy
import export
import numpy as np
import pictures
import scene

job = json.loads(Path(sys.argv[-1]).read_text(encoding="utf-8"))
folder = Path(job["folder"])
LOOK, SIZE = (-1, 0.9, -0.3), (2000, 850)


def shoot(path):
    """The hybrid alone, in its colours."""
    pictures.studio()
    meshes = export.skinned()
    for o in bpy.data.objects:
        if o.type not in ("LIGHT", "CAMERA") and o.name != "Ground" and o not in meshes:
            o.hide_render = True
    points = []
    for o in meshes:
        o.hide_render = False
        points.append(export.values(o.data.vertices, "co", 3) @ np.array(o.matrix_world)[:3, :3].T + np.array(o.matrix_world)[:3, 3])
    pictures.shoot(path, LOOK, np.concatenate(points), SIZE)


def in_the_hybrids_colours(material):
    nodes = material.node_tree.nodes if material.use_nodes else ()
    if "Diffuse" in nodes and "Hybrid colour" in nodes:
        nodes["Diffuse"].image = nodes["Hybrid colour"].image


def games_mesh(ob):
    """The game's own finest mesh of the body whose rig this is on, or None if it isn't on one."""
    found = [o for o in bpy.data.objects if o.type == "MESH" and o != ob and ob.parent and o.parent == ob.parent
             and any(c.name.endswith("_L0") for c in o.users_collection)]
    return max(found, key=lambda o: len(o.data.polygons)).data if found else None


def fill_in(me, game, skin):
    """cobra-tools only exports a mesh that has everything the game's meshes have. On skin none of it can be seen, so it is taken from the body's own.
    skin: the corners of its triangles. Feathers have a use for the second UV map, and keep theirs."""
    for key, value in game.items():
        me[key] = value
    for layer in game.uv_layers:
        if layer.name == export.uv_map(me).name:
            continue
        spot = np.median(export.values(layer.uv, "vector", 2), 0).astype(np.float32)
        mine = me.uv_layers.get(layer.name)
        places = export.values(mine.uv, "vector", 2) if mine else np.tile(spot, (len(me.loops), 1))
        places[skin.ravel()] = spot
        (mine or me.uv_layers.new(name=layer.name, do_init=False)).uv.foreach_set("vector", places.astype(np.float32).ravel())
    for layer in game.color_attributes:
        if layer.name not in me.color_attributes:
            colour = np.median(export.values(layer.data, "color", 4), 0)
            new = me.color_attributes.new(layer.name, layer.data_type, layer.domain)
            new.data.foreach_set("color", np.tile(colour, len(new.data)).astype(np.float32))
    first = export.uv_map(me)
    first.active = first.active_render = True


export.open_file(job["blend"])
for material in {m for o in export.skinned() for m in o.data.materials if m}:
    in_the_hybrids_colours(material)                            # the new diffuse has them, so compare with them
shoot(job["pictures"][0])

export.open_file(job["blend"])
with np.load(job["uv"]) as stored:
    uv = stored["uv"] * [1, -1] + [0, 1]                        # Blender counts V upwards
new = scene.skin(job["name"], job["files"], None)
scene._image(new.node_tree.nodes, job["original"], "Original colours", (-700, 600), colour=True)
old, at = set(), 0
for ob in export.skinned():
    me = ob.data
    loops, slots = export.triangles(me)
    replaced = np.array([bool(m) and m.get("chimera_source") in job["labels"] for m in me.materials])
    mine = replaced[slots]
    layer = export.uv_map(me)
    values = export.values(layer.uv, "vector", 2)
    values[loops[mine]] = uv[at:at + mine.sum()]
    at += mine.sum()
    layer.uv.foreach_set("vector", values.astype(np.float32).ravel())

    kept = [m for m, r in zip(me.materials, replaced) if not r]
    number = np.where(replaced, 0, np.cumsum(~replaced))
    of_face = number[export.numbers(me.polygons, "material_index")].astype(np.int32)
    old |= {m for m, r in zip(me.materials, replaced) if r}
    me.materials.clear()
    for m in [new] + kept:
        me.materials.append(m)
    me.polygons.foreach_set("material_index", of_face)
    if game := games_mesh(ob):
        fill_in(me, game, loops[mine])
    me.update()
    for m in filter(None, kept):                                # their pictures move along, so the folder is complete
        in_the_hybrids_colours(m)
        for node in m.node_tree.nodes if m.use_nodes else ():
            if node.type != "TEX_IMAGE" or not node.image:
                continue
            path = Path(bpy.path.abspath(node.image.filepath)).resolve()
            if path.is_file() and Path(job["export"]).resolve() in path.parents:
                there = folder / path.relative_to(Path(job["export"]).resolve())
                there.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, there)
                node.image.filepath = str(there)
for m in old:
    bpy.data.materials.remove(m)

if job["fbx"]:
    scene.write_fbx(job["fbx"])
bpy.context.preferences.filepaths.save_version = 0
bpy.ops.outliner.orphans_purge(do_local_ids=True, do_linked_ids=False, do_recursive=True)
bpy.ops.wm.save_as_mainfile(filepath=job["new_blend"], relative_remap=True)
bpy.ops.file.make_paths_relative()
bpy.ops.wm.save_mainfile()
shoot(job["pictures"][1])
