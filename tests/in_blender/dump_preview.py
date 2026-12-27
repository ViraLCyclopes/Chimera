"""Opens the exported .blend, then the FBX in an empty scene, and writes what is in them."""
import json
import os
import sys
from pathlib import Path

import bpy
import numpy as np

blend, fbx, out = sys.argv[-3:]


def dump():
    bpy.context.view_layer.update()
    meshes = [o for o in bpy.data.objects if o.type == "MESH"]
    rig = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    ob, me = meshes[0], meshes[0].data
    world = np.array(ob.matrix_world)
    co = np.empty(len(me.vertices) * 3, np.float32)
    me.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3) @ world[:3, :3].T + world[:3, 3]
    me.calc_loop_triangles()                    # what a quad is made of, and what gets drawn
    loops = np.empty(len(me.loop_triangles) * 3, np.int32)
    me.loop_triangles.foreach_get("loops", loops)
    corner = np.empty(len(me.loops), np.int32)
    me.loops.foreach_get("vertex_index", corner)
    corner = corner[loops]
    uv = np.empty(len(me.loops) * 2, np.float32)
    me.uv_layers[0].uv.foreach_get("vector", uv)
    normal = np.empty(len(me.loops) * 3, np.float32)
    me.corner_normals.foreach_get("vector", normal)
    drawn = np.concatenate([co[corner], uv.reshape(-1, 2)[loops], normal.reshape(-1, 3)[loops]], axis=1).reshape(-1, 24)

    by_name = {b.name: np.zeros(3) for b in rig.data.bones}
    uses = np.bincount(corner, minlength=len(co))
    for v in me.vertices:
        for g in v.groups:
            by_name[ob.vertex_groups[g.group].name] += g.weight * uses[v.index] * co[v.index]
    heads = {b.name: list(rig.matrix_world @ b.head_local) for b in rig.data.bones}
    index = {b.name: b["index"] for b in rig.pose.bones if "index" in b}
    order = sorted(index, key=index.get)

    diffuse = []
    for m in me.materials:
        node = next((n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
        links = list(node.inputs["Base Color"].links) if node else []
        while links:
            n = links.pop().from_node
            if n.type == "TEX_IMAGE" and "diffuse" in n.image.filepath.lower():
                diffuse.append(os.path.basename(bpy.path.abspath(n.image.filepath)))
            links += [l for i in n.inputs for l in i.links]
    images = [i for i in bpy.data.images if i.source == "FILE"]

    seam = me.attributes.get("seam")
    open_seams = quads_on_ring = 0
    if seam:
        faces = np.zeros(len(me.edges), int)
        edge = np.empty(len(me.loops), np.int32)
        me.loops.foreach_get("edge_index", edge)
        np.add.at(faces, edge, 1)
        quads_on_ring = sum(p.loop_total == 4 and max(seam.data[v].value for v in p.vertices) > 0.999 for p in me.polygons)
        open_seams = sum(faces[e.index] == 1 and all(seam.data[v].value > 0 for v in e.vertices) for e in me.edges)
    return {
        "meshes": len(meshes), "vertices": co.tolist(), "triangles": len(me.loop_triangles), "drawn": drawn.tolist(),
        "quads": sum(p.loop_total == 4 for p in me.polygons), "quads_on_ring": quads_on_ring,
        "marked_seams": sum(e.use_seam for e in me.edges), "corner_uvs": uv.reshape(-1, 2).tolist(),
        "heads_by_name": heads, "heads_by_index": [heads[n] for n in order],
        "weighted_corners_by_name": {n: v.tolist() for n, v in by_name.items()},
        "weighted_corners_by_index": [by_name[n].tolist() for n in order],
        "actions": [a.name for a in bpy.data.actions],
        "posed_bones": sum(max(abs(b.matrix_basis[r][c] - (r == c)) for r in range(4) for c in range(4)) > 1e-5 for b in rig.pose.bones),
        "skin_materials": len(me.materials), "diffuse_files": diffuse,
        "sources": [m["chimera_source"] for m in me.materials if "chimera_source" in m],
        "on_rig": [list(a.vector) for a in me.attributes["on_rig"].data] if "on_rig" in me.attributes else None,
        "open_edges_at_seams": int(open_seams),
        "missing_images": [i.filepath for i in images if not os.path.exists(bpy.path.abspath(i.filepath))],
    }


result = {}
bpy.ops.wm.open_mainfile(filepath=blend)
result["blend"] = dump()
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.fbx(filepath=fbx) if hasattr(bpy.types, "IMPORT_SCENE_OT_fbx") else bpy.ops.wm.fbx_import(filepath=fbx)
result["fbx"] = dump()
Path(out).write_text(json.dumps(result))
