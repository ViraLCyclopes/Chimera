import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path[:0] = [str(Path(__file__).resolve().parents[2]), str(Path(__file__).resolve().parents[2] / "blender")]
import numpy as np
import scene
from core.bundle import Piece, Skeleton

rest = np.tile([0, 0, 0, 1, 0, 1, 0, 1, 1, 1.0], (2, 1))
skeleton = Skeleton(["a", "a"], np.array([-1, 0]), rest, np.zeros(2, bool))
piece = Piece("m", True, 0, np.eye(3), np.eye(3), np.zeros((3, 2)), np.array([[0, 1, 2]]),
              np.array([[0, 0, 0, 0], [1, 0, 0, 0], [0, 1, 0, 0]]),
              np.array([[1, 0, 0, 0], [1, 0, 0, 0], [.5, .5, 0, 0.0]]), np.zeros(3))
rig = scene.make_armature("rig", skeleton)
mesh = scene.make_mesh("mesh", [piece], rig, scene.plain_materials([piece], (200, 200, 200)))
bone_of = {b.name: b["index"] for b in rig.pose.bones}
found = {}
for v in mesh.data.vertices:
    row = [0.0, 0.0]
    for g in v.groups:
        row[bone_of[mesh.vertex_groups[g.group].name]] = round(g.weight, 4)
    found[str(int(np.argmax(v.co)))] = row
Path(sys.argv[-1]).write_text(json.dumps(found))
