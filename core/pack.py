"""Puts the UV islands of several textures into one square. Islands are moved and evenly scaled, never turned or flipped:
the normal maps and the game's UV-tiled scales depend on their direction."""
from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageDraw
from scipy.ndimage import binary_dilation
from scipy.signal import fftconvolve
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

GRID = 512              # packing works on cells of this many to a side
LOOK = 1024             # and shared texture is looked for at this many
MOST = 4                # times its own pixels: more room than that is of no use to a texture


@dataclass
class Layout:
    stack: np.ndarray       # (t,) per triangle: islands that share texture form one stack and stay on each other
    shift: np.ndarray       # (t,2) whole squares to take off its UVs first
    source: np.ndarray      # per stack
    scales: np.ndarray      # per source, new UV length / old
    offsets: np.ndarray     # (stacks,2)

    def apply(self, corners):
        """New UVs for (t,3,2) old ones."""
        scale = self.scales[self.source[self.stack]]
        return (corners - self.shift[:, None]) * scale[:, None, None] + self.offsets[self.stack][:, None]


def layout(corners, source, area, sides, size=2048, margin=8):
    """corners: (t,3,2) UVs. source: per triangle, whose texture. area: per triangle, on the skin.
    sides: per source, how many pixels its texture is wide. margin: pixels between stacks."""
    stack, shift, of_stack = _stacks(corners, source)
    moved = corners - shift[:, None]
    present = np.unique(source)
    sides = np.asarray(sides, float)
    uv_area = np.bincount(source, _flat_area(moved), len(sides))
    skin = np.bincount(source, area, len(sides))
    fineness = sides * np.sqrt(np.maximum(uv_area, 1e-12) / np.maximum(skin, 1e-12))       # its pixels per metre of skin

    def scales(wanted):
        """Every source gets at least its own pixels, and more when it would stay under the wanted fineness."""
        return sides / size * np.clip(wanted / fineness, 1, MOST)

    shapes = [moved[stack == i] for i in range(len(of_stack))]
    pack = lambda s: _pack(shapes, s[of_stack], max(1, int(np.ceil(margin / size * GRID))) + 1)
    plain = scales(0)
    if (offsets := pack(plain)) is None:                        # not even their own pixels fit: all shrink alike
        best = _search(lambda k: pack(plain * k), 0.0, 1.0)
        return Layout(stack, shift, of_stack, plain * best[0], best[1])
    low, high = fineness[present].min(), fineness[present].max() * MOST
    if (all_of_it := pack(scales(high))) is not None:
        return Layout(stack, shift, of_stack, scales(high), all_of_it)
    found = _search(lambda k: pack(scales(low * (high / low) ** k)), 0.0, 1.0)
    if found[1] is None:
        return Layout(stack, shift, of_stack, plain, offsets)
    return Layout(stack, shift, of_stack, scales(low * (high / low) ** found[0]), found[1])


def _search(attempt, low, high, steps=9):
    """The largest value between low and high that works, and what it gave."""
    best = low, None
    for _ in range(steps):
        middle = (low + high) / 2
        found = attempt(middle)
        if found is None:
            high = middle
        else:
            low, best = middle, (middle, found)
    return best


def _flat_area(corners):
    a, b = corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0]
    return np.abs(a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]) / 2


def _stacks(corners, source):
    """Which triangles must stay together. Returns stack per triangle, squares to take off, and each stack's source."""
    keys = np.concatenate([np.repeat(source, 3)[:, None], corners.reshape(-1, 2).round(6)], axis=1)
    corner = np.unique(keys, axis=0, return_inverse=True)[1].reshape(-1, 3)
    island = _joined(np.concatenate([corner[:, :2], corner[:, 1:]]), corner.max() + 1)[corner[:, 0]]
    island = np.unique(island, return_inverse=True)[1]
    count = island.max() + 1
    least = np.full((count, 2), np.inf)
    np.minimum.at(least, np.repeat(island, 3), corners.reshape(-1, 2))
    shift = np.floor(least + 1e-4)
    of_island = np.zeros(count, int)
    of_island[island] = source

    order = np.argsort(island, kind="stable")
    parts = np.split(corners[order], np.cumsum(np.bincount(island))[:-1])
    links = []
    for s in np.unique(source):
        seen = np.full((LOOK, LOOK), -1)
        for i in np.flatnonzero(of_island == s):
            drawn = _draw((parts[i] - shift[i]) * LOOK, (LOOK, LOOK))
            others, shared = np.unique(seen[drawn], return_counts=True)
            for other, pixels in zip(others, shared):
                if other >= 0 and pixels > max(4, 0.05 * min(drawn.sum(), (seen == other).sum())):
                    links.append((i, other))
            seen[drawn & (seen < 0)] = i
    stack = _joined(np.array(links).reshape(-1, 2), count)
    of_stack = np.zeros(stack.max() + 1, int)
    of_stack[stack] = of_island
    return stack[island], shift[island], of_stack


def _joined(pairs, count):
    graph = coo_matrix((np.ones(len(pairs)), (pairs[:, 0], pairs[:, 1])), shape=(count, count))
    return connected_components(graph, directed=False)[1]


def _draw(triangles, shape):
    """The cells some triangles touch. Coordinates in cells, x across."""
    image = Image.new("1", (shape[1], shape[0]))
    draw = ImageDraw.Draw(image)
    for t in triangles.reshape(-1, 6).tolist():
        draw.polygon(t, fill=1, outline=1)
    return np.asarray(image)


def _pack(shapes, scales, gap):
    """Largest first, each as near to the corner as it goes. Returns the offsets, or None when they don't all fit."""
    drawn = []
    for shape, scale in zip(shapes, scales):
        cells = shape * scale * GRID
        low = np.floor(cells.reshape(-1, 2).min(0))
        wide, high = (np.ceil(cells.reshape(-1, 2).max(0)) - low).astype(int) + 1 + 2 * gap
        if max(wide, high) > GRID:
            return None
        drawn.append((_draw(cells - low + gap, (high, wide)), low))
    full = np.zeros((GRID, GRID), np.float32)
    offsets = np.zeros((len(shapes), 2))
    for i in sorted(range(len(drawn)), key=lambda i: (-drawn[i][0].sum(), i)):
        cells, low = drawn[i]
        around = binary_dilation(cells, iterations=gap, structure=np.ones((3, 3)))
        free = fftconvolve(full, around[::-1, ::-1].astype(np.float32), mode="valid") < 0.5
        y, x = np.nonzero(free)
        if not len(y):
            return None
        best = np.argmin(np.maximum(y + cells.shape[0], x + cells.shape[1]) * 4 * GRID + y + x)
        full[y[best]:y[best] + cells.shape[0], x[best]:x[best] + cells.shape[1]] += cells
        offsets[i] = (np.array([x[best], y[best]]) + gap - low) / GRID
    return offsets
