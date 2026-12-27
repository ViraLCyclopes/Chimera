"""One UV map and one set of textures for a hybrid whose parts each still have their own. Works on the arrays that
blender/read_export.py takes from an export, whichever kind it is."""
import json
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from core.atlas import Joins, Texels, move
from core.layerfiles import Source, write
from core.layers import SEEN, SLOTS, choose, merge, read, shown
from core.pack import layout

SIZE, SMALL = 2048, 1024
NO_WARP = (127, 128)            # what the game's own maps have where nothing is shifted
COLOURS = [(230, 120, 60), (90, 170, 230), (230, 220, 80), (150, 210, 100), (200, 110, 210), (120, 220, 210), (240, 150, 170)]


class CombineError(Exception):
    pass


@dataclass
class Skin:
    """The triangles of the hybrid's skin, from all of its meshes."""
    uv: np.ndarray          # (t,3,2) as in the game, V downwards
    place: np.ndarray       # (t,3,3) on the rig
    seam: np.ndarray        # (t,3)
    source: np.ndarray      # (t,)
    shown: np.ndarray       # (t,3,3) as the export has it, which on the rig is the same place
    half: float             # half the longest side of the export's model


@dataclass
class Combined:
    uv: np.ndarray          # (t,3,2) new UVs, in the order of the Skin
    name: str               # what the textures are called after
    notes: list


def combine(export, about, skin, out):
    """export: folder. about: its chimera.json. out: folder for the new textures; layers.json goes beside it."""
    export, out = Path(export), Path(out)
    sources = about["sources"]
    folders = [export / s["folder"] for s in sources]
    prefix = [s["skin"] for s in sources]
    name = prefix[0] if prefix[0] != "diffuse" else sources[0]["model_id"].rsplit("/", 1)[-1].lower()

    # in an order that does not depend on the export, so that both kinds give the same textures
    order, turn = _same_order(skin)
    corner = lambda values: np.take_along_axis(values[order], turn.reshape(-1, 3, *[1] * (values.ndim - 2)), 1)
    old, place, seam, source = corner(skin.uv), corner(skin.place), corner(skin.seam), skin.source[order]

    skin_area = np.linalg.norm(np.cross(place[:, 1] - place[:, 0], place[:, 2] - place[:, 0]), axis=1) / 2
    uv_area = np.abs(np.cross(old[:, 1] - old[:, 0], old[:, 2] - old[:, 0])) / 2
    original = [_picture(f, f"{p}.pbasediffusetexture.png", "diffuse.png") for f, p in zip(folders, prefix)]
    gone = [f / f"{p}.pbasediffusetexture.png" for f, p, o in zip(folders, prefix, original) if o is None]
    gone += [export / s["painted"] for s in sources if s["painted"] and not (export / s["painted"]).is_file()]
    if gone:
        raise CombineError("Missing from the export: " + ", ".join(map(str, gone)))
    original = [o[..., :3] for o in original]
    laid = layout(old, source, skin_area, [i.shape[1] for i in original], SIZE)
    new = laid.apply(old)
    joins = Joins(old, new, source, place, seam)
    with ThreadPoolExecutor(2) as pool:
        big, small = pool.map(lambda size: Texels(laid, new, seam, place, size), (SIZE, SMALL))

    total = lambda values: np.bincount(source, values, len(sources))
    metres = np.sqrt(total(skin_area) / np.maximum(total(uv_area), 1e-12))         # per whole step in the old UVs
    bodies = [read(f, p, s["radius"], s["size"], m, m / k) for f, p, s, m, k in zip(folders, prefix, sources, metres, laid.scales)]
    share = _shares(bodies, old, source, skin_area)
    # by how much texture a part gets, not how much skin: a head is small, but it is where the detail is and where people look
    room = total(uv_area) * laid.scales ** 2
    weight = [s * k for s, k in zip(share, room / room.sum() / np.maximum(total(skin_area) / skin_area.sum(), 1e-12))]
    choice = choose([(b.layers, w) for b, w in zip(bodies, weight)])

    painted = [o if s["painted"] is None else _open(export / s["painted"])[..., :3] for o, s in zip(original, sources)]
    normals = [_normal(f, p) for f, p in zip(folders, prefix)]
    steeper = [(1 - bodies[0].normal_contrast) / max(1 - b.normal_contrast, 0.05) for b in bodies]
    normals = [None if n is None else _slopes(n, k) for n, k in zip(normals, steeper)]
    ao = [_channels(f, p, "pbaseaotexture", "RG", "ao.png") for f, p in zip(folders, prefix)]
    warp = [_channels(f, p, "playered_warpoffset", ("RG",), None) for f, p in zip(folders, prefix)]
    patterns = [_pattern(f) for f in folders]
    levels = [None if p is None else plain_level(p[1]) for p in patterns]
    has_pattern = about.get("pattern", True)            # exports of before have no say in it
    masks = [None if b.masks is None else merge(b.masks.reshape(-1, len(b.layers)), g).reshape(*b.masks.shape[:2], SLOTS)
             for b, g in zip(bodies, choice.goes)]

    out.mkdir(parents=True)
    (out / "original colours").mkdir()
    save = lambda pixels, file: Image.fromarray(pixels if pixels.ndim == 2 or pixels.shape[2] > 1 else pixels[..., 0]).save(out / file, compress_level=4)

    def colours(images, file):
        save(joins.match(move(images, big), big), file)

    def normal():
        if all(n is None for n in normals):
            return
        made = move(normals, big, (128, 128, 82, 180))
        bump = big.flatten(made[..., :2], (127.5, 127.5))
        rest = joins.match(made[..., 2:], big)
        x, y = (bump[..., c] / 127.5 - 1 for c in (0, 1))
        z = np.rint(127 + 127 * np.sqrt(np.clip(1 - x * x - y * y, 0, 1))).astype(np.uint8)
        save(np.dstack([bump, z]), f"{name}.pbasenormaltexture_RG.png")
        save(rest[..., 0], f"{name}.pbasenormaltexture_B.png")
        save(rest[..., 1], f"{name}.pbasenormaltexture_A.png")

    def occlusion():
        if any(a is not None for a in ao):
            made = joins.match(move(ao, small, 255), small)
            for c, letter in enumerate("RG"):
                save(made[..., c], f"{name}.pbaseaotexture_{letter}.png")

    def warping():
        if any(w is not None for w in warp):
            made = small.flatten(move(warp, small, NO_WARP), NO_WARP)
            save(np.dstack([made, np.full(made.shape[:2], 253, np.uint8)]), f"{name}.playered_warpoffset_RG.png")

    def pattern():
        if not has_pattern:
            for file in _pattern_files(folders[0]):     # the body's skins use different ones, and each has a plain level of its own
                own = _open(file)[..., 0]
                save_pattern(np.full_like(own, plain_level(own)), file.name)
        elif patterns[0] is not None:
            level = [None if p is None else _level(p[1], own, levels[0]) for p, own in zip(patterns, levels)]
            made = joins.match(move(level, big, levels[0]), big)
            save_pattern(made, patterns[0][0])

    def save_pattern(level, file):
        save(np.dstack([level] * 3 + [np.full(level.shape[:2], 255, np.uint8)]), file)

    def blendweights(piece):
        if any(m is not None for m in masks):
            own = [None if m is None else m[..., piece * 4:piece * 4 + 4] for m in masks]
            made = joins.match(move(own, big), big)
            for c, letter in enumerate("RGBA"):
                save(made[..., c], f"{name}.playered_blendweights_[{piece:02d}]_{letter}.png")

    with ThreadPoolExecutor(4) as pool:
        jobs = [pool.submit(colours, painted, f"{name}.pbasediffusetexture.png"),
                pool.submit(colours, original, f"original colours/{name}.pbasediffusetexture.png"),
                pool.submit(normal), pool.submit(occlusion), pool.submit(warping), pool.submit(pattern)]
        jobs += [pool.submit(blendweights, piece) for piece in range(4)]
        for job in jobs:
            job.result()

    labels = [s["label"] for s in sources]
    (out.parent / "layers.json").write_text(json.dumps(_list(labels, bodies, share, weight, choice), indent=1), encoding="utf-8")
    _draw_map(out.parent / "uv_map.png", out / f"{name}.pbasediffusetexture.png", new, source, labels)
    back = np.empty_like(new)
    np.put_along_axis(back, turn[..., None], new, 1)
    result = np.empty_like(back)
    result[order] = back
    notes = _room(labels, laid, original, source) + [""] + _patterns(labels, patterns, levels, has_pattern) + _left_out(labels, folders, patterns if has_pattern else [None] * len(patterns))
    notes += [""] + _layers(labels, bodies, share, weight, choice) + [""]
    donors = [Source(label, f, p, b, s["radius"] * s["size"] * k, scale)
              for label, f, p, b, s, k, scale in zip(labels, folders, prefix, bodies, sources, _larger(skin, len(sources)), laid.scales)]
    made = {re.sub(r"_(\[\d+\]_)?[RGBA]+$", "", f.stem[len(name) + 1:]) for f in out.glob(f"{name}.*.png")}
    return Combined(result, name, notes + write(out.parent / "layer files", donors, choice, skin.half, made))


def _larger(skin, count):
    """Per source: how many times longer its skin is in the export than on the rig. What a join reshaped does not count."""
    use = (skin.seam == 0).all(1)
    area = lambda place: np.bincount(skin.source[use], np.linalg.norm(np.cross(place[use, 1] - place[use, 0], place[use, 2] - place[use, 0]), axis=1), count)
    shown, on_rig = area(skin.shown), area(skin.place)
    return np.sqrt(np.divide(shown, on_rig, out=np.ones(count), where=on_rig > 0))


def _same_order(skin):
    """Triangles by source, UVs and place, and per triangle which corner comes first."""
    key = np.concatenate([skin.uv.round(5), skin.place.round(3)], 2)
    first = np.lexsort(key.transpose(2, 0, 1)[::-1], axis=1)[:, 0]
    turn = (first[:, None] + np.arange(3)) % 3
    key = np.take_along_axis(key, turn[..., None], 1).reshape(len(key), -1)
    order = np.lexsort((*key.T[::-1], skin.source))
    return order, turn[order]


# ---- reading ----

def _open(path):
    a = np.asarray(Image.open(path))
    return a.reshape(*a.shape[:2], -1)


def _picture(folder, *names):
    return next((_open(folder / n) for n in names if n and (folder / n).is_file()), None)


def _channels(folder, prefix, kind, parts, otherwise):
    """A two-channel map: in one file per channel, or both in one."""
    found = [_picture(folder, f"{prefix}.{kind}_{p}.png") for p in parts]
    if any(f is None for f in found):
        one = _picture(folder, otherwise) if otherwise else None
        return None if one is None else np.repeat(one[..., :1], 2, 2)
    return found[0][..., :2] if len(parts) == 1 else np.concatenate([f[..., :1] for f in found], 2)


def _normal(folder, prefix):
    """Slopes, and the two maps packed with them; the last is roughness."""
    slopes = _picture(folder, f"{prefix}.pbasenormaltexture_RG.png", "normal.png")
    if slopes is None:
        return None
    h, w = slopes.shape[:2]
    rest = []
    for letter, neutral in (("B", 82), ("A", 180)):
        one = _picture(folder, f"{prefix}.pbasenormaltexture_{letter}.png")
        rest.append(np.full((h, w, 1), neutral, np.uint8) if one is None or one.shape[:2] != (h, w) else one[..., :1])
    return np.concatenate([slopes[..., :2], *rest], 2)


def _slopes(normal, steeper):
    """The body's material has one setting for how strong the normal map is, so a donor's own goes into its map."""
    if abs(steeper - 1) < 1e-6:
        return normal
    x, y = (normal[..., c] / 127.5 - 1 for c in (0, 1))
    z = np.sqrt(np.clip(1 - x * x - y * y, 1e-4, 1))
    x, y = x / z * steeper, y / z * steeper
    long = np.sqrt(x * x + y * y + 1)
    out = normal.copy()
    out[..., 0], out[..., 1] = (np.rint(127.5 + 127.5 * v / long).clip(0, 255) for v in (x, y))
    return out


def _pattern(folder):
    """(file name, map) of the plainest pattern set, or None. The feathers' own are not wanted here."""
    found = _pattern_files(folder)
    return (found[0].name, _open(found[0])[..., :1]) if found else None


def _pattern_files(folder):
    return sorted(folder.glob("*patternset_*.u_basepatternmap.png"), key=lambda f: ("_01." not in f.name, len(f.name), f.name))


def plain_level(pattern):
    """A pattern map holds places on a 32-step colour strip. The most common one is where nothing is painted."""
    return int(np.bincount(pattern.ravel(), minlength=256).argmax())


def _level(pattern, own, wanted):
    if abs(own - wanted) <= 4:                                  # half a step: the same place on the strip
        return pattern
    return (pattern.astype(int) + wanted - own).clip(0, 255).astype(np.uint8)


def _shares(bodies, old, source, area):
    """Per source, the part of all skin on which each of its layers is what one sees."""
    a, b = np.random.default_rng(0).random((2, 12))
    a, b = np.where(a + b > 1, 1 - a, a), np.where(a + b > 1, 1 - b, b)
    points = old[:, None, 0] * (1 - a - b)[:, None] + old[:, None, 1] * a[:, None] + old[:, None, 2] * b[:, None]
    out = []
    for s, body in enumerate(bodies):
        mine = source == s
        if body.masks is None or not mine.any():
            out.append(np.zeros(len(body.layers)))
            continue
        h, w = body.masks.shape[:2]
        x, y = np.floor(points[mine, :, 0] * w).astype(int) % w, np.floor(points[mine, :, 1] * h).astype(int) % h
        seen = shown(body.masks[y, x] / 255).mean(1)
        out.append(seen.T @ area[mine] / area.sum())
    return out


# ---- telling about it ----

def _list(labels, bodies, share, weight, choice):
    """layers.json: what is in each of the 16 slots, with the settings it had on its own dinosaur."""
    def one(s, i):
        layer = bodies[s].layers[i]
        return {"from": labels[s], "layer": layer.number, "channel": layer.channel, "swatch": layer.swatch, "share": round(float(share[s][i]), 5),
                "projected": layer.projected, "tile_metres": round(layer.tile, 4)}

    slots, dropped, unused = [], [], []
    for n, kept in enumerate(choice.slots):
        if kept is None:
            slots.append(None)
            continue
        s, i = kept
        slots.append({"slot": n + 1, **one(s, i), "transform": bodies[s].layers[i].transform, "settings": bodies[s].layers[i].params,
                      "also": [{**one(t, j), "unlike": round(choice.costs[t][j], 3)} for t, goes in enumerate(choice.goes)
                               for j, g in enumerate(goes) if g == n and (t, j) != kept]})
    for s, goes in enumerate(choice.goes):
        for i, g in enumerate(goes):
            if g is None:
                (dropped if weight[s][i] >= SEEN[bodies[s].layers[i].kind] else unused).append(one(s, i))
    exact = sum(share[s][i] for s, goes in enumerate(choice.goes) for i, g in enumerate(goes) if g is not None and choice.slots[g] == (s, i))
    return {"exact": round(float(exact / max(sum(s.sum() for s in share), 1e-12)), 4), "slots": slots, "dropped": dropped, "unused": unused}


def _layers(labels, bodies, share, weight, choice):
    about = _list(labels, bodies, share, weight, choice)
    short = lambda o: f"{o['from']} {o['layer']} ({o['swatch'].removeprefix('swatch_')}, on {o['share']:.1%} of the skin)"
    lines = [f"Scale layers: the game allows {SLOTS}. {about['exact']:.0%} of the skin keeps its very own layer."]
    for n, slot in enumerate(about["slots"]):
        if slot is None:
            lines.append(f"    {n + 1:2}  empty")
            continue
        lines.append(f"    {n + 1:2}  {short(slot)}")
        lines += [f"          now looks like it: {short(o)}{', quite different' if o['unlike'] > 0.6 else ''}" for o in slot["also"]]
    if about["dropped"]:
        lines += ["  Dropped, so what lies under them shows:"] + [f"        {short(o)}" for o in about["dropped"]]
    if about["unused"]:
        lines.append(f"  {len(about['unused'])} more layers show on next to nothing of this hybrid and are gone.")
    return lines + [f"  {label} has no layer files, so its skin has no scales of its own." for label, b in zip(labels, bodies) if not b.layers]


def _room(labels, laid, original, source):
    lines = ["One UV map. Size of each dinosaur's pictures in it, against its own files:"]
    for s in np.unique(source):
        lines.append(f"    {labels[s]}: {laid.scales[s] * SIZE / original[s].shape[1]:.2f} times")
    if min(laid.scales[s] * SIZE / original[s].shape[1] for s in np.unique(source)) < 0.999:
        lines.append("    Under 1.00 means some detail is lost: there is more skin than fits one map.")
    return lines


def _patterns(labels, patterns, levels, has_pattern):
    if patterns[0] is None:
        return ["The body has no pattern map, so the combined skin has none either."]
    if not has_pattern:
        return ["The pattern is off: every pattern map of the body is plain, so none of its skins shows one in the game."]
    moved = [f"{label} (from {own})" for label, own in zip(labels, levels) if own is not None and abs(own - levels[0]) > 4]
    lines = [f"Pattern map: every part keeps its own shapes, but the body's patterns decide the colours. Plain skin is {levels[0]}."]
    if moved:
        lines.append("    Brought to that level: " + ", ".join(moved))
    without = [label for label, p in zip(labels, patterns) if p is None]
    if without:
        lines.append("    Plain, because they have no pattern map: " + ", ".join(without))
    return lines


def _left_out(labels, folders, patterns):
    lines = []
    for label, folder, pattern in zip(labels, folders, patterns):
        left = [f.name for ending in ("pbasetransmissiontexture_RG", "u_basepatchworkmap") for f in sorted(folder.glob(f"*.{ending}.png"))]
        left += [f.name for f in sorted(folder.glob("*variantset*.pbasediffusetexture.png"))]
        left += [f.name for f in _pattern_files(folder) if pattern and f.name != pattern[0]]
        if left:
            lines.append(f"Not in the combined textures, from {label}: " + ", ".join(left))
    return lines


def _draw_map(path, diffuse, new, source, labels):
    picture = Image.eval(Image.open(diffuse).convert("RGB"), lambda v: v // 2)
    draw = ImageDraw.Draw(picture)
    for t, s in zip((new * SIZE).reshape(-1, 6).tolist(), source.tolist()):
        draw.polygon(t, outline=COLOURS[s % len(COLOURS)])
    whole = Image.new("RGB", (SIZE, SIZE + 60), (20, 20, 20))
    whole.paste(picture, (0, 0))
    draw, x = ImageDraw.Draw(whole), 20
    for s, label in enumerate(labels):
        if (source == s).any():
            draw.text((x, SIZE + 12), label, fill=COLOURS[s % len(COLOURS)], font_size=30)
            x += int(draw.textlength(label, font_size=30)) + 40
    whole.save(path)
