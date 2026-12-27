"""Takes the skin out of an exported .blend as it is now, with whatever was changed there by hand."""
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import export
import numpy as np

job = json.loads(Path(sys.argv[-1]).read_text(encoding="utf-8"))
export.open_file(job["blend"])
found, other, low, high = [], {}, [], []
for ob in export.skinned():
    me, loops, slots = ob.data, *export.triangles(ob.data)
    corners = export.numbers(me.loops, "vertex_index")
    source = np.array([job["labels"].index(m["chimera_source"]) if m and m.get("chimera_source") in job["labels"] else -1
                              for m in me.materials] or [-1])[slots]
    co = export.values(me.vertices, "co", 3)
    low, high = low + [co.min(0)], high + [co.max(0)]
    there = export.values(me.attributes["on_rig"].data, "vector", 3) if "on_rig" in me.attributes else co
    there = np.where((there == 0).all(1)[:, None], co, there)        # a vertex added by hand has no place there
    seam = export.values(me.attributes["seam"].data, "value", 1)[:, 0] if "seam" in me.attributes else np.zeros(len(co))
    uv = export.values(export.uv_map(me).uv, "vector", 2) * [1, -1] + [0, 1]
    mine = source >= 0
    found.append({"uv": uv[loops][mine], "place": there[corners[loops]][mine], "shown": co[corners[loops]][mine], "seam": seam[corners[loops]][mine], "source": source[mine]})
    for i, m in enumerate(me.materials):
        if (count := int((slots == i).sum())) and not (m and m.get("chimera_source") in job["labels"]):
            name = m.name if m else "(no material)"
            other[name] = other.get(name, 0) + count
half = float((np.max(high, 0) - np.min(low, 0)).max() / 2) if found else 0.0        # as cobra-tools sets the size of the model
np.savez(job["out"], other=json.dumps(other), half=half, **{k: np.concatenate([f[k] for f in found]) for k in found[0]} if found else {})
