"""Opens the rig .blend and writes what is in it, at rest and in the test pose."""
import json
import os
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path[:0] = [str(Path(__file__).resolve().parents[2]), str(Path(__file__).resolve().parents[2] / "blender")]
import bpy
import numpy as np
from pictures import pose
from scene import game_names

blend, out = sys.argv[-2:]
bpy.ops.wm.open_mainfile(filepath=blend)
hybrid = bpy.data.collections["Hybrid on base rig"].objects[0]
rig = next(m.object for m in hybrid.modifiers if m.type == "ARMATURE")
bones = sorted(rig.pose.bones, key=lambda b: b["index"])
base = next(o for o in bpy.data.objects if o.type == "MESH" and o.parent == rig and o != hybrid and "_L0" in o.name)


def places(ob):
    me = ob.evaluated_get(bpy.context.evaluated_depsgraph_get()).to_mesh()
    co = np.empty(len(me.vertices) * 3, np.float32)
    me.vertices.foreach_get("co", co)
    return co.reshape(-1, 3) @ np.array(ob.matrix_world)[:3, :3].T + np.array(ob.matrix_world)[:3, 3]


me = hybrid.data
rest = places(hybrid)
result = {
    "bones_in_order": game_names(rig), "heads_by_index": [list(rig.matrix_world @ b.bone.head_local) for b in bones],
    "base_armature": rig.name, "base_vertices": places(base).tolist(),
    "hybrid": {"armature": hybrid.parent.name, "vertices": rest.tolist(),
               "groups_without_bone": [g.name for g in hybrid.vertex_groups if g.name not in rig.data.bones],
               "sources": [m["chimera_source"] for m in me.materials],
               "diffuse_files": [m.node_tree.nodes["Diffuse"].image.name for m in me.materials],
               "on_rig": [list(a.vector) for a in me.attributes["on_rig"].data],
               "most_weights_per_vertex": max(len(v.groups) for v in me.vertices)},
    "missing_images": [i.filepath for i in bpy.data.images if i.source == "FILE" and not os.path.exists(bpy.path.abspath(i.filepath))]}
for collection in bpy.data.collections:
    collection.hide_viewport = False        # Blender does not pose what it does not show
base_rest = places(base)
pose(rig)
bpy.context.view_layer.update()
posed = places(hybrid)


def growth(ob, rest, posed):
    """How many times longer each edge got; edges under 1 cm count as unchanged."""
    ends = np.array([e.vertices[:] for e in ob.data.edges])
    before, after = (np.linalg.norm(at[ends[:, 0]] - at[ends[:, 1]], axis=1) for at in (rest, posed))
    return ends, np.where(before > 0.01, after / np.maximum(before, 1e-9), 1)


edges, grown = growth(hybrid, rest, posed)
corner = np.empty(len(me.loops), np.int32)
me.loops.foreach_get("edge_index", corner)
seam = np.array([a.value for a in me.attributes["seam"].data])
at_join = (seam[edges] > 0).any(1)
result["posed"] = {
    "open_edges_at_seams": int(((np.bincount(corner, minlength=len(edges)) == 1) & (seam[edges] > 0).all(1)).sum()),
    "moved": float(np.linalg.norm(posed - rest, axis=1).max()),
    "growth_at_joins": float(grown[at_join].max()), "growth_elsewhere": float(grown[~at_join].max()),
    "growth_of_base": float(growth(base, base_rest, places(base))[1].max())}
print("##", {k: v for k, v in result["posed"].items()})
Path(out).write_text(json.dumps(result))
