"""What someone does by hand with a combined file: put the hybrid in the place of the body's finest mesh and export with cobra-tools."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "blender"))
import bpy
import scene

blend, body, ms2 = sys.argv[-3:]
scene.cobra_addon()
bpy.ops.wm.open_mainfile(filepath=blend)
hybrid = next(o for o in bpy.data.collections["Hybrid on base rig"].objects if o.type == "MESH")
finest = bpy.data.collections[f"{body}_L0"]
for old in list(finest.objects):
    bpy.data.objects.remove(old)
bpy.data.collections["Hybrid on base rig"].objects.unlink(hybrid)
finest.objects.link(hybrid)
for name in ("Hybrid on base rig", "Preview"):
    for o in list(bpy.data.collections[name].objects):
        bpy.data.objects.remove(o)
    bpy.data.collections.remove(bpy.data.collections[name])
bpy.data.materials[body].name = "before"
hybrid.data.materials[0].name = body
for collection in bpy.data.collections:
    collection.hide_viewport = False
bpy.context.scene.cobra.game = "Jurassic World Evolution 3"
print("EXPORTED", bpy.ops.export_scene.cobra_ms2(filepath=ms2))
