"""Writes every mesh of some .blend or .fbx files: job = [[file, out.npz], ...]"""
import json
import os
import sys
from pathlib import Path

import bpy
import numpy as np


def colour(material):
    """The picture that is its colour, if it's just a picture."""
    links = material.node_tree.nodes["Principled BSDF"].inputs["Base Color"].links if material and material.use_nodes else ()
    return next((os.path.basename(bpy.path.abspath(l.from_node.image.filepath)) for l in links if l.from_node.type == "TEX_IMAGE"), None)


for blend, out in json.loads(Path(sys.argv[-1]).read_text(encoding="utf-8")):
    if blend.endswith(".fbx"):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.ops.import_scene.fbx(filepath=blend) if hasattr(bpy.types, "IMPORT_SCENE_OT_fbx") else bpy.ops.wm.fbx_import(filepath=blend)
    else:
        bpy.ops.wm.open_mainfile(filepath=blend, load_ui=False)
    if bpy.context.object and bpy.context.object.mode != "OBJECT":       # no UVs to be had while editing
        bpy.ops.object.mode_set(mode="OBJECT")
    arrays, about = {}, {"meshes": {}, "missing": [], "images": []}
    for ob in bpy.data.objects:
        if ob.type != "MESH":
            continue
        me = ob.data
        me.calc_loop_triangles()
        n = len(me.loop_triangles)
        loops, face = np.empty(n * 3, np.int32), np.empty(n, np.int32)
        me.loop_triangles.foreach_get("loops", loops)
        me.loop_triangles.foreach_get("polygon_index", face)
        corner, slot, co = np.empty(len(me.loops), np.int32), np.empty(len(me.polygons), np.int32), np.empty(len(me.vertices) * 3, np.float32)
        me.loops.foreach_get("vertex_index", corner)
        me.polygons.foreach_get("material_index", slot)
        me.vertices.foreach_get("co", co)
        arrays[ob.name + "|co"] = co.reshape(-1, 3)[corner[loops]].reshape(-1, 3, 3)
        arrays[ob.name + "|slot"] = slot[face]
        if me.uv_layers:
            uv = np.empty(len(me.loops) * 2, np.float32)
            me.uv_layers[0].uv.foreach_get("vector", uv)
            arrays[ob.name + "|uv"] = uv.reshape(-1, 2)[loops].reshape(-1, 3, 2) * [1, -1] + [0, 1]
        if "UV1" in me.uv_layers:
            uv = np.empty(len(me.loops) * 2, np.float32)
            me.uv_layers["UV1"].uv.foreach_get("vector", uv)
            arrays[ob.name + "|cards"] = uv.reshape(-1, 2)[loops].reshape(-1, 3, 2) * [1, -1] + [0, 1]
        for key, size in (("seam", 1), ("on_rig", 3)):
            if key in me.attributes:
                v = np.empty(len(me.vertices) * size, np.float32)
                me.attributes[key].data.foreach_get("value" if size == 1 else "vector", v)
                arrays[f"{ob.name}|{key}"] = v.reshape(-1, size)[corner[loops]].reshape(n, 3, size)
        weights = np.zeros((len(me.vertices), 4), np.float32)
        for v in me.vertices:
            for k, g in enumerate(sorted(v.groups, key=lambda g: g.group)[:4]):
                weights[v.index, k] = g.group + g.weight / 2
        arrays[ob.name + "|weights"] = weights
        about["meshes"][ob.name] = {"faces": len(me.polygons), "uv_maps": len(me.uv_layers),
                                    "materials": [m.name if m else None for m in me.materials],
                                    "sources": [m.get("chimera_source") if m else None for m in me.materials],
                                    "images": [{n.name: os.path.normpath(bpy.path.abspath(n.image.filepath)) for n in m.node_tree.nodes
                                                if n.type == "TEX_IMAGE"} if m and m.use_nodes else {} for m in me.materials],
                                    "colour": [colour(m) for m in me.materials],
                                    "cut_out": [bool(m and m.use_nodes and m.node_tree.nodes["Principled BSDF"].inputs["Alpha"].is_linked) for m in me.materials]}
    for i in bpy.data.images:
        if i.source == "FILE" and i.users:
            path = os.path.normpath(bpy.path.abspath(i.filepath))
            about["images"].append(path)
            if not os.path.exists(path):
                about["missing"].append(path)
    np.savez(out, about=json.dumps(about), **arrays)
