"""The game's scale layers: reading each dinosaur's list, and fitting the lists of several into the 16 one body can have.

Layers are drawn over each other in order. Each has a swatch (the scale pattern), its settings, and a mask in the blendweights.
How a mask covers what is under it is the game's own rule, from the shader copy in the JWE3 Variant Tools."""
import json
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image

SLOTS = 16
SWATCHES = json.loads((Path(__file__).parent / "swatches.json").read_text(encoding="utf-8"))
STARTS = 40                 # of the search for the best 16
SKIN, HORN, MOUTH = range(3)
SEEN = {SKIN: 0.0005, HORN: 0.0001, MOUTH: 0.0001}      # of all skin: a layer that shows on less counts as unused
OTHER_KIND, OTHER_NUMBER = 50.0, 0.1
LOST = 1.0                  # what a mouth, teeth or claws without their layer cost, however small: more than all scales together


@dataclass
class Layer:
    number: int             # from 1, as the game's skins count them
    swatch: str
    channel: int            # of the blendweights
    params: dict
    projected: bool         # put on from the sides, else along the UVs
    tile: float             # length of one repeat on the finished skin, in metres
    transform: str = ""
    name: str = ""          # the swatch as the game writes it
    per_uv: float = 1.0     # length on the finished skin of one whole step in the new UV map
    bump: float = 1.0       # what its height scale is multiplied by before it shows

    @property
    def kind(self):
        if "mouth" in self.swatch or "tongue" in self.swatch:
            return MOUTH
        return HORN if self.swatch in ("swatch_bone", "swatch_nail") or SWATCHES.get(self.swatch, {}).get("colour") == 0 else SKIN


@dataclass
class Body:
    layers: list
    masks: np.ndarray | None        # (h,w,layers), 0 to 255
    height_scale: float
    normal_contrast: float


@dataclass
class Choice:
    slots: list             # 16 x (source, index of its layer) or None
    goes: list              # per source, per layer: its slot, or None when nothing shows of it or it is dropped
    exact: float            # share of the layered skin that keeps its very own layer
    costs: list             # per source, per layer: how unlike its slot is, 0 to 1


def read_list(folder, skin):
    """(file, [(channel, swatch, settings file)] per layer) of a dinosaur's exported layer list, or (None, [])."""
    files = sorted(Path(folder).glob("*layers.dinosaurmateriallayers"), key=lambda f: (not f.name.lower().startswith(skin.lower()), len(f.name), f.name))
    rows, channel = [], 0
    for node in ET.parse(files[0]).getroot().iter("layer") if files else ():
        rows.append((channel, *((node.findtext(k) or "").strip() for k in ("texture_fgm_name", "transform_fgm_name"))))
        channel += int(node.get("increment_channel", "1"))
    return (files[0] if files else None), rows


def read(folder, skin, radius, size, metres_per_uv, metres_per_new=None):
    """A dinosaur's layers from its exported files. radius, size: see manifest. metres_per_uv: length on the finished
    skin of one whole step in its old UVs; metres_per_new: in the new ones."""
    folder = Path(folder)
    body = _values(folder / f"{skin}.fgm")
    number = lambda key, otherwise: body.get(key, [otherwise])[0]
    layers, height = [], number("pLayered_HeightScale", 1.0)
    files = {f.stem.lower(): f for f in folder.glob("*.fgm")}
    for i, (channel, swatch, transform) in enumerate(read_list(folder, skin)[1]):
        if swatch.lower() not in ("", "none", "0"):
            params = _values(files[transform.lower()]) if transform.lower() in files else {}
            projected = bool(params.get("pUVEnableProjection", [0])[0])
            repeats = float(np.sqrt(np.prod(np.abs(params.get("pUVTile", [1, 1]))))) or 1.0
            layers.append(Layer(i + 1, swatch.lower(), channel, params, projected,
                                (radius * size if projected else metres_per_uv) / repeats, transform, swatch, metres_per_new or metres_per_uv,
                                height * (1.0 if projected else radius * size / metres_per_uv)))
    masks = _masks(folder, skin, layers) if layers else None
    return Body(layers if masks is not None else [], masks, height, number("pNormalContrast", 0.0))


def _values(path):
    """The settings in an extracted .fgm."""
    if not path.is_file():
        return {}
    return {a.get("name"): [float(v) for v in a.findtext("value").split()]
            for a in ET.parse(path).getroot().findall("./attributes/attribinfo") if a.findtext("value")}


def _masks(folder, skin, layers):
    out = []
    for layer in layers:
        path = folder / f"{skin}.playered_blendweights_[{layer.channel // 4:02d}]_{'RGBA'[layer.channel % 4]}.png"
        if not path.is_file():
            return None
        out.append(np.asarray(Image.open(path).convert("L")))
    return np.stack(out, -1)


# ---- how masks work ----

def covering(mask):
    """How much of what lies under it a layer hides, for a mask from 0 to 1 and equal heights."""
    m = np.clip(mask, 0, 1)
    t = 2 * m * m * (3 - 2 * m) - 1
    return 0.5 + 0.5 * t * np.abs(t)


def mask_for(cover):
    """The mask that covers this much."""
    b = 2 * np.clip(cover, 0, 1) - 1
    smooth = (np.sign(b) * np.sqrt(np.abs(b)) + 1) / 2
    return 0.5 - np.sin(np.arcsin(np.clip(1 - 2 * smooth, -1, 1)) / 3)


def shown(masks):
    """How much of each layer is on top. masks: (..., layers), 0 to 1, in drawing order."""
    cover = covering(masks)
    left = np.cumprod(1 - cover[..., ::-1], axis=-1)[..., ::-1]             # what the layer itself and all above let through
    above = np.concatenate([left[..., 1:], np.ones((*left.shape[:-1], 1))], -1)
    return cover * above


def merge(masks, goes):
    """(n,layers) masks from 0 to 255 -> (n,16). Layers in one slot cover together what they covered apart."""
    out = np.zeros((len(masks), SLOTS), np.uint8)
    for slot in {g for g in goes if g is not None}:
        own = [i for i, g in enumerate(goes) if g == slot]
        if len(own) == 1:
            out[:, slot] = masks[:, own[0]]
        else:
            through = np.prod(1 - covering(masks[:, own] / 255), axis=1)
            out[:, slot] = np.rint(255 * mask_for(1 - through))
    return out


# ---- which layers stay ----

def unlike(a, b):
    """How a's skin changes when it gets b instead: 0 for the same look, 1 for nothing in common."""
    if a is b:
        return 0.0
    if a.kind != b.kind and not (a.kind == b.kind == HORN):
        return OTHER_KIND
    apart = lambda x, y, most: min(1.0, abs(np.log2(max(x, 1e-6) / max(y, 1e-6))) / most)
    one, two = SWATCHES.get(a.swatch), SWATCHES.get(b.swatch)
    stretch = 1.0 if b.projected else a.per_uv / b.per_uv       # along the UVs it repeats per step, however long that is here
    tile, bump = b.tile * stretch, b.bump / stretch
    if a.swatch == b.swatch:
        lut = a.params.get("pRemapLutIndex") != b.params.get("pRemapLutIndex")
        return 0.05 + 0.45 * apart(a.tile, tile, 3) + 0.05 * (a.projected != b.projected) + 0.05 * lut
    if one is None or two is None:          # a swatch from a mod
        return 0.9
    relief = [x.params.get("pHeightScale", [0.02])[0] * by * s["slope"] for x, by, s in ((a, a.bump, one), (b, bump, two))]
    differ = lambda key, most: min(1.0, abs(one[key] - two[key]) / most)
    return (0.2 + 0.3 * apart(a.tile * one["grain"], tile * two["grain"], 3) + 0.15 * apart(*relief, 3) + 0.25 * differ("lines", 0.5)
            + 0.05 * differ("light", 0.2) + 0.05 * differ("rough", 0.2))


def choose(sources):
    """sources: per dinosaur (its layers, the share of all skin each shows on), the body first. The body's layers keep their
    numbers, because the game's skins set colours by layer number."""
    share = [np.array([0 if on < SEEN[x.kind] else on for x, on in zip(layers, s)], float) for layers, s in sources]
    every = [(s, i) for s, (layers, _) in enumerate(sources) for i in range(len(layers)) if share[s][i] > 0]
    look = [sources[s][0][i] for s, i in every]
    lost = [np.array([on if x.kind == SKIN else LOST * (on > 0) for x, on in zip(layers, share[s])]) for s, (layers, _) in enumerate(sources)]
    own = {k: look[k].number - 1 for k, (s, _) in enumerate(every) if s == 0 and look[k].number <= SLOTS}   # its only slot

    # what it costs each layer of each source to go where layer k is; the last row is an empty slot
    price = []
    for s, (layers, _) in enumerate(sources):
        rows = [[unlike(x, look[k]) + (OTHER_NUMBER if s == 0 and x is not look[k] else 0) for x in layers] for k in range(len(every))]
        rows = np.array(rows + [[1e3] * len(layers)]).reshape(len(every) + 1, len(layers))
        price.append(rows * np.where(rows < OTHER_KIND, share[s], share[s] > 0))        # another kind is wrong at any size
    empty = len(every)

    def cost(states):
        return sum((_cheapest(price[s][states].transpose(0, 2, 1), lost[s]) for s in range(len(sources)) if len(share[s])), np.zeros(len(states)))

    state = np.full(SLOTS, empty)
    for k, slot in own.items():
        state[slot] = k
    donors = [k for k, (s, _) in enumerate(every) if s]

    def improved(state):
        best = cost(state[None])[0]
        while True:
            tries = _neighbours(state, donors, own, empty)
            found = cost(tries)
            pick = int(found.argmin())
            if found[pick] > best - 1e-6:
                return state, best
            state, best = tries[pick], found[pick]

    # one step at a time gets stuck, so a few slots are shaken up and it goes on from there
    (state, best), rng = improved(state), np.random.default_rng(0)
    for turn in range(STARTS if donors else 0):
        shaken, some = state.copy(), rng.choice(SLOTS, rng.integers(2, 7), replace=False)
        shaken[some] = empty if turn % 2 else rng.choice(donors, len(some))
        found, value = improved(shaken)
        if value < best - 1e-9:
            state, best = found, value

    goes = [_way(price[s][state].T, lost[s]) if len(share[s]) else [] for s in range(len(sources))]
    goes = [[None if share[s][i] == 0 else g for i, g in enumerate(way)] for s, way in enumerate(goes)]
    used = {g for way in goes for g in way if g is not None}
    slots = [every[k] if k != empty and j in used else None for j, k in enumerate(state)]
    costs = [[None if g is None else unlike(sources[s][0][i], look[state[g]]) for i, g in enumerate(way)] for s, way in enumerate(goes)]
    all_of_it = sum(x.sum() for x in share)
    exact = sum(share[s][i] for s, way in enumerate(goes) for i, g in enumerate(way) if g is not None and slots[g] == (s, i))
    return Choice(slots, goes, float(exact / all_of_it) if all_of_it else 1.0, costs)


def _neighbours(state, donors, own, empty):
    """Every arrangement one step away: a layer put in a slot, or squeezed in between others while they move up into a gap."""
    out = [state]
    for slot in range(SLOTS):
        for k in [*donors, empty] + [k for k, at in own.items() if at == slot]:
            new = state.copy()
            new[slot] = k
            out.append(new)
    movable = [j for j in range(SLOTS) if state[j] not in own]
    for a in range(len(movable)):
        for step in (1, -1):
            run = movable[a:] if step == 1 else movable[a::-1]
            gap = next((n for n, j in enumerate(run) if state[j] == empty), None)
            if not gap:                                         # none to move into, or this very slot
                continue
            moved = state.copy()
            moved[run[1:gap + 1]] = state[run[:gap]]
            for k in donors:
                new = moved.copy()
                new[run[0]] = k
                out.append(new)
    return np.unique(out, axis=0)


def _cheapest(tables, lost):
    """Cost of the best way to send layers to slots without changing their order, or to drop them. tables: (n,layers,16)."""
    best = np.zeros((len(tables), SLOTS + 1))                   # by the last slot used, 0 for none yet
    best[:, 1:] = np.inf
    for i in range(tables.shape[1]):
        reach = np.minimum.accumulate(best, axis=1)[:, 1:]
        best = best + lost[i]
        best[:, 1:] = np.minimum(best[:, 1:], reach + tables[:, i])
    return best.min(1)


def _way(table, lost):
    """The slots of that best way."""
    n = len(table)
    best, came = np.full((n + 1, SLOTS + 1), np.inf), np.zeros((n + 1, SLOTS + 1), int)
    best[0, 0] = 0
    for i in range(n):
        for j in range(SLOTS + 1):
            best[i + 1, j], came[i + 1, j] = best[i, j] + lost[i], -1
            if j:
                k = int(best[i, :j + 1].argmin())
                if best[i, k] + table[i, j - 1] < best[i + 1, j]:
                    best[i + 1, j], came[i + 1, j] = best[i, k] + table[i, j - 1], k
    out, j = [None] * n, int(best[n].argmin())
    for i in range(n, 0, -1):
        if came[i, j] >= 0:
            out[i - 1], j = j - 1, came[i, j]
    return out
