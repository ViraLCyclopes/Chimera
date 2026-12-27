"""An export opened again. Runs inside Blender."""
import bpy
import numpy as np


def open_file(blend):
    bpy.ops.wm.open_mainfile(filepath=blend, load_ui=False)
    if bpy.context.object and bpy.context.object.mode != "OBJECT":          # saved in the middle of editing
        bpy.ops.object.mode_set(mode="OBJECT")
    for ob in bpy.data.objects:
        if ob.mode != "OBJECT":
            with bpy.context.temp_override(object=ob, active_object=ob):
                bpy.ops.object.mode_set(mode="OBJECT")


def skinned():
    """The meshes that have a dinosaur's skin on them, always in the same order."""
    return sorted((o for o in bpy.data.objects if o.type == "MESH" and any(m and "chimera_source" in m for m in o.data.materials)),
                  key=lambda o: o.name)


def uv_map(me):
    return me.uv_layers.get("UV0") or me.uv_layers.active


def triangles(me):
    """What gets drawn: (t,3) numbers of face corners, and each triangle's material slot."""
    me.calc_loop_triangles()
    face = numbers(me.loop_triangles, "polygon_index")
    return numbers(me.loop_triangles, "loops", 3).reshape(-1, 3), numbers(me.polygons, "material_index")[face]


def numbers(items, key, width=1):
    out = np.empty(len(items) * width, np.int32)
    items.foreach_get(key, out)
    return out


def values(items, key, width):
    out = np.empty(len(items) * width, np.float32)
    items.foreach_get(key, out)
    return out.reshape(-1, width).astype(np.float64)
