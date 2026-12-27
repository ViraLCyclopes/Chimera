"""Moves the pixels of several dinosaurs' textures to their place in one shared map, and evens out the joins."""
import numpy as np
from scipy.ndimage import distance_transform_edt
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree

PAST = 8                # pixels past an island's edge where the old texture still goes on; further out its edge is repeated


class Texels:
    """What every pixel of a new map shows. UVs count downwards, as in the game."""

    def __init__(self, layout, corners, seam, places, size):
        """corners: (t,3,2) new UVs. seam: (t,3), places: (t,3,3), both per corner."""
        triangle, share = _draw(corners * size, size)
        self.inside = triangle >= 0
        distance, nearest = distance_transform_edt(~self.inside, return_indices=True)
        nearest = tuple(nearest)
        triangle, share = triangle[nearest], share[nearest]
        stack = layout.stack[triangle]
        self.source = layout.source[stack]
        y, x = np.mgrid[:size, :size]
        far = distance > PAST * size / 2048 + 0.5
        x, y = np.where(far, nearest[1], x), np.where(far, nearest[0], y)
        spot = (np.stack([x, y], -1) + 0.5) / size
        self.uv = (spot - layout.offsets[stack]) / layout.scales[self.source][..., None]
        self.seam = np.einsum("yxk,yxk->yx", share, seam[triangle])
        self.place = np.einsum("yxk,yxkd->yxd", share, places[triangle])

    def flatten(self, made, neutral, start=0.6):
        """Fade to a neutral value close to the joins, for what can not be averaged across them."""
        near = self.seam > start
        out = made.copy()
        keep = 1 - _ease((self.seam[near] - start) / (1 - start))[:, None]
        out[near] = np.rint(neutral + (made[near] - np.asarray(neutral, float)) * keep).clip(0, 255)
        return out


def move(images, texels, neutral=0):
    """One (h,w,channels) picture per source, or None where it has none. Returns the new map, (size,size,channels)."""
    channels = next(i.shape[2] for i in images if i is not None)
    out = np.empty((*texels.source.shape, channels), np.uint8)
    out[:] = np.asarray(neutral, np.uint8)
    for s, image in enumerate(images):
        where = np.flatnonzero(texels.source == s)
        if image is None or not len(where):
            continue
        for part in np.array_split(where, max(1, len(where) // 500_000)):
            out.reshape(-1, channels)[part] = _sample(image, texels.uv.reshape(-1, 2)[part])
    return out


class Joins:
    """The rings where two dinosaurs meet. Both sides get the same value there, halfway between them."""

    def __init__(self, old, new, source, places, seam):
        """All per corner of every triangle: old and new UVs, the place in space, how close to a join. source: per triangle."""
        ring = seam.ravel() > 0.999
        whose = np.repeat(source, 3)[ring]
        place, spot = places.reshape(-1, 3)[ring], new.reshape(-1, 2)[ring]
        keys = np.concatenate([whose[:, None], old.reshape(-1, 2)[ring].round(6), place.round(5)], 1)
        first = np.unique(keys, axis=0, return_index=True)[1] if len(keys) else np.zeros(0, int)
        self.source, self.place, self.uv = whose[first], place[first], spot[first]
        count = len(first)
        touching = cKDTree(self.place).query_pairs(1e-4, output_type="ndarray") if count else np.zeros((0, 2), int)
        # the two halves of a body lie on each other in the texture, so one spot there can be two places in space
        texel = np.unique(keys[first][:, :3], axis=0, return_inverse=True)[1].ravel() if count else np.zeros(0, int)
        order = np.argsort(texel, kind="stable")
        same = np.stack([order[:-1], order[1:]], 1)[texel[order[:-1]] == texel[order[1:]]] if count else touching
        self.group = _joined(np.concatenate([touching, same]), count)
        meets = np.zeros(count, bool)
        if len(touching):
            other = self.source[touching[:, 0]] != self.source[touching[:, 1]]
            meets[np.isin(self.group, self.group[touching[other].ravel()])] = True
        self.source, self.place, self.uv = self.source[meets], self.place[meets], self.uv[meets]
        self.group = np.unique(self.group[meets], return_inverse=True)[1].ravel()

    def match(self, made, texels):
        if not len(self.source):
            return made
        values = self._around(made, texels)
        # halfway between the dinosaurs that meet, however many corners each has there
        pairs, pair = np.unique(np.stack([self.group, self.source], 1), axis=0, return_inverse=True)
        pair = pair.ravel()
        mean = _mean(values, pair, len(pairs))
        change = _mean(mean, pairs[:, 0], self.group.max() + 1)[self.group] - values
        out = made.copy()
        near = texels.seam > 0
        for s in np.unique(self.source):
            mine = self.source == s
            where = near & (texels.source == s)
            if not where.any():
                continue
            tree = cKDTree(self.place[mine])
            k = min(6, mine.sum())
            spacing = np.median(tree.query(self.place[mine], k=min(3, mine.sum()))[0][..., -1]) + 1e-6
            far, which = tree.query(texels.place[where], k=k)
            far, which = far.reshape(-1, k), which.reshape(-1, k)
            weight = 1 / (far ** 2 + spacing ** 2)
            weight /= weight.sum(1, keepdims=True)
            delta = np.einsum("nk,nkc->nc", weight, change[mine][which])
            out[where] = np.rint(made[where] + _ease(texels.seam[where])[:, None] * delta).clip(0, 255)
        return out

    def _around(self, made, texels):
        """The colour near each ring point on its own side, without the finest detail."""
        size = len(made)
        reach = max(2, round(8 * size / 2048))
        step = np.arange(-reach, reach + 1)
        dy, dx = (g.ravel() for g in np.meshgrid(step, step, indexing="ij"))
        centre = np.floor(self.uv * size).astype(int)
        x, y = (centre[:, None, 0] + dx).clip(0, size - 1), (centre[:, None, 1] + dy).clip(0, size - 1)
        weight = np.exp(-(dx ** 2 + dy ** 2) / (2 * (reach / 2) ** 2)) * (texels.inside[y, x] & (texels.source[y, x] == self.source[:, None]))
        alone = weight.sum(1) < 1e-9
        weight[alone, len(dx) // 2] = 1
        return np.einsum("nk,nkc->nc", weight / weight.sum(1, keepdims=True), made[y, x].astype(float))


def _mean(values, group, count):
    total = np.zeros((count, values.shape[1]))
    np.add.at(total, group, values)
    return total / np.bincount(group, minlength=count)[:, None]


def _ease(x):
    x = np.clip(x, 0, 1)
    return x * x * (3 - 2 * x)


def _joined(pairs, count):
    graph = coo_matrix((np.ones(len(pairs)), (pairs[:, 0], pairs[:, 1])), shape=(count, count))
    return connected_components(graph, directed=False)[1]


def _draw(corners, size):
    """Per pixel, the first triangle over its middle (-1 for none) and how much of each corner it has."""
    triangle = np.full(size * size, -1)
    share = np.zeros((size * size, 3), np.float32)
    low = np.ceil(corners.min(1) - 0.5).astype(int).clip(0, size)
    high = (np.floor(corners.max(1) - 0.5).astype(int) + 1).clip(0, size)
    wide, tall = np.maximum(high - low, 0).T
    a, b = corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0]
    double = a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]
    pixels = np.where(np.abs(double) > 1e-9, wide * tall, 0)
    order = np.arange(len(corners))[::-1]                       # the last one drawn stays, so the first triangle wins
    chunk = np.cumsum(pixels[order]) // 4_000_000
    for c in np.unique(chunk):
        these = order[(chunk == c) & (pixels[order] > 0)]
        if not len(these):
            continue
        t = np.repeat(these, pixels[these])
        nth = np.arange(len(t)) - np.repeat(np.cumsum(pixels[these]) - pixels[these], pixels[these])
        x, y = low[t, 0] + nth % wide[t], low[t, 1] + nth // wide[t]
        px, py = x + 0.5 - corners[t, 0, 0], y + 0.5 - corners[t, 0, 1]
        second = (px * b[t, 1] - py * b[t, 0]) / double[t]
        third = (a[t, 0] * py - a[t, 1] * px) / double[t]
        over = (second >= -1e-9) & (third >= -1e-9) & (second + third <= 1 + 1e-9)
        spot = y[over] * size + x[over]
        # within a chunk numpy keeps the last value written to a place, which is the order wanted
        triangle[spot] = t[over]
        share[spot] = np.stack([1 - second - third, second, third], 1)[over]
    return triangle.reshape(size, size), share.reshape(size, size, 3)


def _sample(image, uv):
    """Smooth (cubic) reading of a picture that repeats."""
    h, w = image.shape[:2]
    x, y = uv[:, 0] * w - 0.5, uv[:, 1] * h - 0.5
    x0, y0 = np.floor(x).astype(int), np.floor(y).astype(int)
    out = np.zeros((len(uv), image.shape[2]), np.float32)
    across, down = _cubic(x - x0), _cubic(y - y0)
    flat = image.reshape(h * w, -1)
    for j in range(4):
        row = (y0 + j - 1) % h * w
        for i in range(4):
            out += (across[i] * down[j])[:, None] * flat[row + (x0 + i - 1) % w]
    return np.rint(out).clip(0, 255).astype(np.uint8)


def _cubic(f):
    f = f.astype(np.float32)
    return ((-f + 2) * f - 1) * f / 2, ((3 * f - 5) * f * f + 2) / 2, ((-3 * f + 4) * f + 1) * f / 2, (f - 1) * f * f / 2
