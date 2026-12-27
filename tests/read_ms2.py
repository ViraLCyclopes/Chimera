"""Reads the finest mesh of a model with cobra-tools, in a process of its own: read_ms2.py <file.ms2> <model> <out.npz>"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import numpy as np

from core import cobra

file, model, out = sys.argv[1:]
cobra.start()
from generated.formats.ms2 import Ms2File       # noqa: E402

ms2 = Ms2File()
ms2.load(file, read_editable=True)
ob = next(m for m in ms2.model_infos if m.name.lower() == model).model.lods[0].objects[0]
mesh = ob.mesh
np.savez(out, material=ob.material.name, positions=np.array(mesh.vertices), triangles=np.array(mesh.tris),
         uv0=np.array(mesh.uvs[:, 0]), uv1=np.array(mesh.uvs[:, 1]), weights=np.array(mesh.bone_weights))
