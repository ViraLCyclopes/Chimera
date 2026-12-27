"""What someone might do to an export: move a vertex, model a horn into the mesh, split off a part, add an object."""
import sys

import bmesh
import bpy

blend = sys.argv[-1]
bpy.ops.wm.open_mainfile(filepath=blend, load_ui=False)
ob = next(o for o in bpy.data.objects if o.type == "MESH" and any(m and "chimera_source" in m for m in o.data.materials))
horn = bpy.data.materials.new("Horn")
ob.data.materials.append(horn)
bm = bmesh.new()
bm.from_mesh(ob.data)
bm.verts.ensure_lookup_table()
bm.verts[100].co.z += 1
made = bmesh.ops.create_cone(bm, segments=8, radius1=0.2, radius2=0, depth=1)
for f in {f for v in made["verts"] for f in v.link_faces}:
    f.material_index = len(ob.data.materials) - 1
bm.to_mesh(ob.data)
bm.free()
bpy.context.view_layer.objects.active = ob
for o in bpy.context.selected_objects:
    o.select_set(False)
ob.select_set(True)
bpy.ops.object.mode_set(mode="EDIT")
bpy.ops.mesh.select_all(action="DESELECT")
ob.active_material_index = 1
bpy.ops.object.material_slot_select()
bpy.ops.mesh.separate(type="SELECTED")
bpy.ops.object.mode_set(mode="OBJECT")
bpy.data.objects.new("Note", None)
bpy.context.scene.collection.objects.link(bpy.data.objects["Note"])
bpy.ops.object.mode_set(mode="EDIT")        # saved while still editing
bpy.ops.wm.save_mainfile()
