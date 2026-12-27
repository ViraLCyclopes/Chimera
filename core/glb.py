"""Writes a model as a small binary glTF file. src/Chimera.Core reads it (GlbFile.cs)."""
import json
import struct

import numpy as np

# name in a piece, name in glTF, its type there, and numpy's
POINT_VALUES = (("positions", "POSITION", "VEC3", "<f4"), ("normals", "NORMAL", "VEC3", "<f4"), ("uvs", "TEXCOORD_0", "VEC2", "<f4"),
                ("cards", "TEXCOORD_1", "VEC2", "<f4"), ("joints", "JOINTS_0", "VEC4", "<u2"), ("weights", "WEIGHTS_0", "VEC4", "<f4"))
KINDS = {"<f4": 5126, "<u4": 5125, "<u2": 5123}
FOR_POINTS, FOR_TRIANGLES = 34962, 34963


def write_glb(path, pieces):
    """pieces: dicts with the arrays above, triangles, material, and skin: whether it is the body's skin. Only feathers and such have cards."""
    blob, views, accessors = bytearray(), [], []

    def store(values, shape, kind, purpose):
        values = np.ascontiguousarray(values, dtype=kind)
        views.append({"buffer": 0, "byteOffset": len(blob), "byteLength": values.nbytes, "target": purpose})
        accessors.append({"bufferView": len(views) - 1, "componentType": KINDS[kind], "count": len(values), "type": shape})
        blob.extend(values.tobytes())
        return len(accessors) - 1

    materials = list(dict.fromkeys(p["material"] for p in pieces))
    parts = []
    for p in pieces:
        attributes = {gltf: store(p[name], shape, kind, FOR_POINTS) for name, gltf, shape, kind in POINT_VALUES if name in p}
        first = accessors[attributes["POSITION"]]
        first["min"], first["max"] = p["positions"].min(0).tolist(), p["positions"].max(0).tolist()
        parts.append({"attributes": attributes, "indices": store(p["triangles"], "SCALAR", "<u4", FOR_TRIANGLES),
                      "material": materials.index(p["material"]), "extras": {"skin": bool(p["skin"])}})
    about = json.dumps({
        "asset": {"version": "2.0", "generator": "Chimera"}, "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0}],
        "meshes": [{"primitives": parts}], "materials": [{"name": m} for m in materials],
        "accessors": accessors, "bufferViews": views, "buffers": [{"byteLength": len(blob)}]}).encode()
    about += b" " * (-len(about) % 4)
    with open(path, "wb") as f:
        f.write(struct.pack("<4sII", b"glTF", 2, 28 + len(about) + len(blob)))
        f.write(struct.pack("<I4s", len(about), b"JSON") + about)
        f.write(struct.pack("<I4s", len(blob), b"BIN\0") + blob)
