"""Bending a joined hybrid from the skeleton that joining made for it onto the base dinosaur's own skeleton.

The base skeleton never changes. The body's own skin goes back to where the base has it. Each swapped part gets one
transform per bone that puts its joints on the base's joints, and fades from the body's place into its own bend
between the join and the next joint, so the join itself stays where the base's body ends.
Everything here is in mesh space: metres, Z up, the dinosaur looking along -Y.
"""
import re
from collections import defaultdict
from dataclasses import dataclass, field, replace

import numpy as np
from scipy.sparse import coo_matrix, diags
from scipy.sparse.csgraph import connected_components
from scipy.sparse.linalg import splu
from scipy.spatial import cKDTree

from .check import warnings

ROOTS = {
    "neck": r"def_c_neck1_joint", "head": r"def_c_head_joint", "tail": r"def_c_tail1_joint",
    "{side} arm": r"def_{s}_(armUpr|frontLegUpr|wingUpr|frontFin1)_joint",
    "{side} leg": r"def_{s}_(legUpr|rearLegUpr|rearFin1)_joint",
}
HELPER = re.compile(r"twist|jiggle|driven|helper|wobble|target|breath|flap", re.I)
MOUTH_SKIN = re.compile(r"lip|mouth|nose|nostril", re.I)        # moved by the game's clips, so not worth keeping apart
HEAD, JAW = "def_c_head_joint", "def_c_jaw_joint"
TO_MESH = np.array([[-1, 0, 0, 0], [0, 0, -1, 0], [0, 1, 0, 0], [0, 0, 0, 1.0]])      # as Skeleton.heads()


@dataclass
class Bent:
    pieces: list             # joints now index the base skeleton
    transforms: np.ndarray   # (n,4,4) per joined bone: where it takes its joint and skin
    folded: dict             # donor bone -> base bone that took its weights
    fit: dict                # part -> {"scale", "segments", "notes"}
    warnings: list = field(default_factory=list)     # what deserves a look, in plain words


def bend(b):
    bent = _Bender(b).run()
    bent.warnings = warnings(b, bent)
    return bent


class _Bender:
    def __init__(self, b):
        self.b, self.s, self.base = b, b.skeleton, b.base_skeleton
        self.at, self.base_at = self.s.heads(), self.base.heads()
        self.part, self.base_part = _parts(self.s), _parts(self.base)
        named = {n: i for i, n in enumerate(self.base.names)}
        # Joining also marks bones it only moved, all over the body when new legs tilt it. So go by the swapped parts.
        # Beyond a swapped neck the head counts as moved with it, though it can still be the body's own.
        swapped = {part for part, what in b.parts.items() if what["from"] and part not in b.problems}
        self.own_head = "head" not in swapped
        swapped |= {"head"} if "neck" in swapped else set()
        self.donor = self.s.from_donor & np.array([_kind(p) in swapped or n not in named for p, n in zip(self.part, self.s.names)])
        # a donor's bone and a base bone are the same only when they also belong to the same part
        self.match = np.array([
            named[n] if n in named and (not self.donor[i] or self.base_part[named[n]] == self.part[i]) else -1
            for i, n in enumerate(self.s.names)])
        self.chain = [i for i in range(len(self.s.names)) if self.donor[i] and self.match[i] >= 0
                      and self.s.names[i].startswith("def_") and not HELPER.search(self.s.names[i])]
        self.fit = {}
        self.points = np.concatenate([p.positions for p in b.pieces])
        self.joints = np.concatenate([p.joints for p in b.pieces])
        self.weights = np.concatenate([p.weights for p in b.pieces])
        self.dense = np.zeros((len(self.points), len(self.s.names)))
        for k in range(self.joints.shape[1]):
            np.add.at(self.dense, (np.arange(len(self.dense)), self.joints[:, k]), self.weights[:, k])

    def run(self):
        n = len(self.s.names)
        self.maps = np.full((n, 4, 4), np.nan)
        world, base_world = self.s.world(), self.base.world()
        for i in np.flatnonzero(~self.donor):
            self.maps[i] = TO_MESH @ base_world[self.match[i]] @ np.linalg.inv(world[i]) @ np.linalg.inv(TO_MESH)
        self._own_feet()
        self.over = {}                                          # bone -> how to carry skin past the ends of its stretch
        self.rows = np.zeros((n, len(self.base.names)))         # where each bone's weight goes
        for i in np.flatnonzero(self.match >= 0):
            self.rows[i, self.match[i]] = 1

        self._reseat("neck")
        self._reseat("tail")
        self._find_joins()
        self.eyes = []
        present = dict.fromkeys(self.part[i] for i in np.flatnonzero(self.donor) if self.part[i])
        if "head" in present:
            self._own_head() if self.own_head else self._head()
        for part in present:
            if part in ("neck", "tail"):
                self._spine(part)
            elif part != "head":
                self._limb(part)
        self._inherit()
        points, turns = self._move()
        return self._result(points, turns)

    def _reseat(self, part):
        """Move weight off neck or tail bones a vertex is nowhere near, onto the one it sits on.

        Joining matches bones by name. The last bone of a short neck so becomes one halfway down a long neck, which
        cannot be seen in its rest pose but tears the skin in any other.
        """
        mine = [i for i, n in enumerate(self.s.names) if re.fullmatch(rf"def_c_{part}\d+_joint", n)]
        if len(mine) < 3:
            return
        line = self.at[mine]
        a, b = line[:-1], line[1:]
        used = np.flatnonzero(self.dense[:, mine].sum(1) > 0)
        along = np.einsum("vsi,si->vs", self.points[used, None] - a, b - a) / ((b - a) ** 2).sum(1)
        limited = np.clip(along, 0, 1)
        far = np.linalg.norm(self.points[used, None] - (a + limited[..., None] * (b - a)), axis=2)
        nearest = far.argmin(1)
        seat = nearest + limited[np.arange(len(used)), nearest]             # 2.4 = 40% of the way from bone 2 to 3
        bone = np.arange(len(mine))
        stray = np.abs(bone + 0.5 - seat[:, None]) > 2
        stray[:, -1] &= seat < len(mine) - 2.5                              # the last bone also owns all beyond it
        moved = np.where(stray, self.dense[np.ix_(used, mine)], 0)
        self.dense[np.ix_(used, mine)] -= moved
        self.dense[used, np.array(mine)[np.minimum(seat.round(6).astype(int), len(mine) - 1)]] += moved.sum(1)

    def _find_joins(self):
        """Where donors' skin meets the body's: vertices of the body, the part they belong to, and the body's hold there."""
        source = np.concatenate([np.full(len(p.positions), p.source if p.is_skin else -1) for p in self.b.pieces])
        own = np.where(self.donor, 0, self.dense)
        # the body's own head beyond a new neck hangs on that neck now, so it moves like any swapped part
        triangles, same = self._surface()
        ends = same[triangles[(source[triangles] == 0).all(1)][:, [0, 1, 1, 2]]].reshape(-1, 2)
        sheet = connected_components(coo_matrix((np.ones(len(ends)), ends.T), shape=(same.max() + 1,) * 2), directed=False)[1][same]
        attached = np.zeros(sheet.max() + 1, bool)
        attached[sheet[(own.sum(1) > 0.5) & (source == 0)]] = True
        self.is_body = np.where(source < 0, own.sum(1) > 0.5, (source == 0) & attached[sheet])
        self.group = self._groups(self.dense, self.is_body)
        total = own.sum(1, keepdims=True)
        share = np.divide(own, total, out=np.zeros_like(own), where=total > 1e-6)
        self.held = np.einsum("vb,bij->vij", share, np.where(self.donor[:, None, None], 0, self.maps))
        self.has_own = total[:, 0] > 1e-6
        self.rings = {}
        body, rest = np.flatnonzero(self.is_body & self.has_own), np.flatnonzero(~self.is_body)
        if not len(rest) or not len(body):
            return
        gap, near = cKDTree(self.points[body]).query(self.points[rest])
        touching = gap < 1e-5
        for g in np.unique(self.group[rest[touching]]):
            self.rings[g] = np.unique(body[near[touching & (self.group[rest] == g)]])

    def _join(self, group):
        """The middle of a part's join, now and on the base, and its radius. None when there is no join."""
        ring = self.rings.get(group)
        if ring is None:
            return None
        middle = np.unique(self.points[ring].round(5), axis=0).mean(0)
        return middle, _apply(self.held[ring].mean(0), middle), np.sqrt(((self.points[ring] - middle) ** 2).sum(1).mean())

    # ---- one method per kind of part. Each fills self.maps for the bones it knows ----

    def _head(self):
        """One size for the whole head. The upper head and the jaw are each tilted to the base's own mouth line."""
        head, jaw = self._find(HEAD), self._find(JAW)
        notes = []
        if jaw is None or self.match[jaw] < 0:
            size = self._base_reach(self.base_part, "head", HEAD) / self._reach("head", HEAD)
            self.maps[head] = _about(self.at[head], self.base_at[self.match[head]], size * np.eye(3))
            self.fit["head"] = {"scale": size, "segments": [], "notes": ["No jaw to line up with, so only its size was matched."]}
            return
        pivot, target = self.at[jaw], self.base_at[self.match[jaw]]
        lines = {"upper": self._mouth_line("Upr", jaw), "lower": self._mouth_line("Lwr", jaw)}
        # In the plane the dinosaur is symmetric about, resize plus tilt is one complex number per half.
        fits = {k: (np.conj(p) @ q) / (np.abs(p) ** 2).sum() for k, (p, q, _) in lines.items()}
        size = float(np.sqrt(abs(fits["upper"]) * abs(fits["lower"])))
        for name, bone in (("upper", head), ("lower", jaw)):
            self.maps[bone] = _about(pivot, target, size * _pitch(np.angle(fits[name])))
        tilt = {k: float(np.degrees(np.angle(f))) for k, f in fits.items()}
        notes.append(f"Upper head tilted {tilt['upper']:.0f} degrees, jaw {tilt['lower']:.0f}, to the base's mouth line.")
        if any(from_skin for *_, from_skin in lines.values()):
            notes.append("No lip joints to go by on both, so the mouth line was taken from the snout and chin.")

        for side in "lr":
            eye = self._find(f"def_{side}_eye_joint")
            if eye is None or self.match[eye] < 0:
                continue
            now = _apply(self.maps[head], self.at[eye])
            gap = self.base_at[self.match[eye]] - now
            ball = self.points[(self.weights * (self.joints == eye)).sum(1) > 0.9]
            radius = size * np.median(np.linalg.norm(ball - self.at[eye], axis=1)) if len(ball) else 0.03
            inner = 1.5 * radius
            self.eyes.append((now, gap, inner, max(5 * radius, inner + 2.2 * np.linalg.norm(gap))))
            notes.append(f"{'Left' if side == 'l' else 'Right'} eye moved {100 * np.linalg.norm(gap):.0f} cm to the base's eye joint.")
        self.fit["head"] = {"scale": size, "segments": [], "notes": notes}

    def _own_feet(self):
        """A thickness slider on the body's own legs also pushes the soles down. Bring them back up to the ground."""
        for foot in np.flatnonzero(~self.donor):
            if not self.s.names[foot].lower().endswith("foot_joint") or self.match[foot] < 0:
                continue
            inside = [i for i in range(len(self.s.names)) if self._below(i, foot) and not self.donor[i]]
            ground, base_ground = self._sole(self.s, self.b.pieces, foot), self._sole(self.base, self.b.base_pieces, self.match[foot])
            if ground is None or base_ground is None:
                continue
            ground, ankle = _apply(self.maps[foot], np.array([*self.at[foot][:2], ground]))[2], self.base_at[self.match[foot]][2]
            if ankle - ground > 1e-3 and abs(ground - base_ground) > 1e-3:
                height = np.eye(4)
                height[2, 2] = (ankle - base_ground) / (ankle - ground)
                height[2, 3] = ankle * (1 - height[2, 2])
                self.maps[inside] = height @ self.maps[inside]

    def _own_head(self):
        """The body's own head, which joining resized and tilted to suit the new neck: back to how it was."""
        bones = [i for i in self._in_part("head") if self.match[i] >= 0]
        here, there = self.at[bones], self.base_at[self.match[bones]]
        a, t = here - here.mean(0), there - there.mean(0)
        size = np.linalg.norm(t) / np.linalg.norm(a)
        u, _, v = np.linalg.svd(t.T @ a)                         # the turn that fits best, never a mirror image
        turn = u @ np.diag([1, 1, np.sign(np.linalg.det(u @ v))]) @ v
        self.maps[bones] = _about(here.mean(0), there.mean(0), size * turn)
        self.fit["head"] = {"scale": size, "segments": [], "notes": ["The body's own head, back at its own size."]}

    def _mouth_line(self, half, jaw):
        """Points along one half of the mouth, seen from the jaw hinge, on the donor and the base."""
        found = [i for i in self._in_part("head") if self.match[i] >= 0
                 and re.fullmatch(rf"def_[clr]_lip{half}\d?_joint", self.s.names[i])]
        if any(self.s.names[i] == f"def_c_lip{half}_joint" for i in found):
            p = self.at[found] - self.at[jaw]
            q = self.base_at[self.match[found]] - self.base_at[self.match[jaw]]
            return _plane(p), _plane(q), False
        p = _snout(self.s, self.b.pieces, half) - self.at[jaw]
        q = _snout(self.base, self.b.base_pieces, half) - self.base_at[self.match[jaw]]
        return _plane(p[None]), _plane(q[None]), True

    def _spine(self, part):
        """Neck or tail: joints go to the base's, or are spread along its line when their number differs."""
        name = re.compile(rf"def_c_{part}\d+_joint")
        mine = [i for i in self._in_part(part) if name.fullmatch(self.s.names[i])]
        theirs = [i for i, n in enumerate(self.base.names) if name.fullmatch(n)]
        line = self.base_at[theirs]
        end_size, beyond = 1.0, None
        head = next((i for i, n in enumerate(self.s.names) if n == HEAD), None)
        if part == "neck" and head is not None:
            beyond = self.base.names.index(HEAD)
            end, goal = self.at[head], _apply(self.maps[head], self.at[head])     # wherever the head's own fit puts it
            end_size = np.cbrt(abs(np.linalg.det(self.maps[head][:3, :3])))
            stop = self.base_at[beyond]
            if (goal - stop) @ (stop - line[-1]) > 0:
                line = np.concatenate([line, [stop]])
            else:
                beyond = None
        else:
            end = _tip(self.at[mine], self._skin(self.s, self.b.pieces, part))
            goal = _tip(line, self._skin(self.base, self.b.base_pieces, part))
        joints, line = np.concatenate([self.at[mine], [end]]), np.concatenate([line, [goal]])
        owners = theirs + ([beyond] if beyond is not None else [])
        same = len(mine) == len(theirs)

        # Measure from the join, not from the first joint: the join is where the skin must stay put.
        first = base_first = 0
        join = self._join(_group(part)) if part == "tail" or self.part[mine[0]] == "neck" else None
        if join is not None:
            here, there, _ = join
            way, base_way = _unit(joints[1] - joints[0]), _unit(line[1] - line[0])
            before = int(((joints[:-1] - here) @ way < 0).sum())
            base_before = int(((line[:-1] - there) @ base_way < 0).sum())
            first, base_first = max(before - 1, 0), max(base_before - 1, 0)
            same = same and before == base_before
            joints = np.concatenate([[here], joints[before:]]) if before else joints
            line = np.concatenate([[there], line[base_before:]]) if base_before else line
        along, base_along = _lengths(joints), _lengths(line)
        if part == "tail":
            end_size = np.clip(base_along[-1] / along[-1], 0.5, 1.5)
        places = np.append(base_along[:len(joints) - 1] if same else along[:-1] / along[-1] * base_along[-1], base_along[-1])
        goals = np.stack([np.interp(places, base_along, line[:, k]) for k in range(3)], axis=1)

        owners = owners[base_first:]
        starts = base_along[:len(owners)]
        stretch = []
        for k, i in enumerate(mine[first:]):
            middle = (along[k] + along[k + 1]) / 2 / along[-1]
            length = self._stretch(i, joints[k], joints[k + 1], goals[k], goals[k + 1], 1 + (end_size - 1) * middle)
            stretch.append(length)
            # its weight goes to the base bones that own the stretch of the line it now lies on
            shares = np.clip(np.minimum(places[k + 1], np.append(starts[1:], np.inf)) - np.maximum(places[k], starts), 0, None)
            self.rows[i] = 0
            np.add.at(self.rows[i], owners, shares / shares.sum())
        for i in mine[:first]:                                   # inside the body, before the join
            self.maps[i], self.over[i] = self.maps[mine[first]], self.over[mine[first]]
            if not same:
                self.rows[i] = 0
                self.rows[i, owners[0]] = 1
        notes = [] if len(mine) == len(theirs) else [f"{len(mine)} joints spread over the base's {len(theirs)}."]
        self.fit[part] = {"scale": base_along[-1] / along[-1], "segments": stretch, "notes": notes}

    def _limb(self, part):
        """Leg, arm, wing or fin: every joint goes to the base's joint of the same name."""
        nodes = [i for i in self.chain if self.part[i] == part]
        if not nodes:
            return
        above = {i: self._above(i, nodes) for i in nodes}
        kids = defaultdict(list)
        for i in nodes:
            kids[above[i]].append(i)
        below = {}
        for i in reversed(nodes):
            below[i] = sum(1 + below[k] for k in kids[i])

        def after(i):
            """The bones this one points at: the child with most below it, or all of them."""
            order = sorted(kids[i], key=lambda k: -below[k])
            return order[:1] if len(order) > 1 and below[order[0]] > below[order[1]] else order

        main = [nodes[0]]
        while len(after(main[-1])) == 1 and "foot" not in self.s.names[main[-1]].lower():
            main += after(main[-1])
        mine, theirs = _lengths(self.at[main]), _lengths(self.base_at[self.match[main]])
        ratio = theirs[-1] / mine[-1] if mine[-1] > 0 else 1.0
        foot = main[-1] if self.s.names[main[-1]].lower().endswith("foot_joint") else None
        if foot is not None and None in (self._sole(self.s, self.b.pieces, foot), self._sole(self.base, self.b.base_pieces, self.match[foot])):
            foot = None                                          # some wings have a foot bone without any skin
        size = np.clip(self._spread(kids[foot], ratio) if foot is not None else ratio, 0.4, 2.5)
        if foot is not None and len(kids[foot]) > 1:
            size *= self._thickness(part)

        stretch, join = [], self._join(part)
        for i in nodes:
            if foot is not None and self._below(i, foot):
                continue
            if i in main and i != main[-1]:
                k = main.index(i)
                thick = 1 + (size - 1) * (mine[k] + mine[k + 1]) / 2 / mine[-1]
            else:
                thick = size
            to = after(i)
            start, goal = self.at[i], self.base_at[self.match[i]]
            if to and i == main[0] and join is not None and (self.at[to].mean(0) - join[0]) @ (self.at[to].mean(0) - start) > 0:
                start, goal, _ = join                            # as for the neck: the join is what must stay put
            if to and np.linalg.norm(self.at[to].mean(0) - start) > 1e-3:
                length = self._stretch(i, start, self.at[to].mean(0), goal, self.base_at[self.match[to]].mean(0), thick)
                if i in main:
                    stretch.append(length)
            else:
                turn = _rotation_of(self.maps[above[i]]) if above[i] is not None else np.eye(3)
                self.maps[i] = _about(self.at[i], self.base_at[self.match[i]], thick * turn)
        notes = []
        if foot is not None:
            notes.append(self._foot(foot, [i for i in nodes if self._below(i, foot)], after, above, size))
        self.fit[part] = {"scale": ratio, "segments": stretch, "notes": notes}

    def _foot(self, foot, nodes, after, above, size):
        """A foot stays upright. Its height is set so that its sole meets the ground where the base's does."""
        ground = self._sole(self.s, self.b.pieces, foot)
        base_ground = self._sole(self.base, self.b.base_pieces, self.match[foot])
        ankle, base_ankle = self.at[foot][2] - ground, self.base_at[self.match[foot]][2] - base_ground
        height = np.clip(base_ankle / ankle if ankle > 1e-3 else size, size / 2, size * 2)
        toes = [i for i in nodes if above[i] == foot]
        turn, middle, base_middle = np.eye(2), None, None
        if len(toes) > 1:                                        # turned as the base's row of toes is
            at, to = self.at[toes][:, :2], self.base_at[self.match[toes]][:, :2]
            middle, base_middle = at.mean(0), to.mean(0)
            z = np.conj((at - middle) @ [1, 1j]) @ ((to - base_middle) @ [1, 1j])
            turn = np.array([[z.real, -z.imag], [z.imag, z.real]]) / max(abs(z), 1e-9)
        turns = {}
        for i in nodes:
            start, goal = self.at[i], self.base_at[self.match[i]]
            to = after(i) if i != foot else []
            if i in toes and not to and middle is not None:      # stubby toes keep their places in the foot
                start, goal = middle, base_middle
            flat = size * turns.get(above[i], turn)
            turns[i] = flat / size
            if to:
                a, t = (self.at[to].mean(0) - start)[:2], (self.base_at[self.match[to]].mean(0) - goal)[:2]
                long, long_goal = np.linalg.norm(a), np.linalg.norm(t)
                if long > 1e-3 and long_goal > 1e-3:
                    a, t = a / long, t / long_goal
                    cos, sin = a @ t, a[0] * t[1] - a[1] * t[0]
                    turns[i] = np.array([[cos, -sin], [sin, cos]])
                    flat = turns[i] @ (size * np.eye(2) + (long_goal / long - size) * np.outer(a, a))
            m = np.eye(4)
            m[:2, :2], m[:2, 3] = flat, goal[:2] - flat @ start[:2]
            m[2, 2], m[2, 3] = height, base_ground - height * ground
            self.maps[i] = m
        return f"Foot made {size:.2f} times as wide and {height:.2f} times as high."

    # ---- moving the skin ----

    def _stretch(self, bone, start, end, goal, goal_end, thick):
        """Give a bone the move that takes one line to another. Returns how much longer the line got."""
        self.maps[bone], length = _segment(start, end, goal, goal_end, thick)
        self.over[bone] = start, _unit(end - start), np.linalg.norm(end - start), (thick - length) * _unit(goal_end - goal)
        return length

    def _inherit(self):
        """Helpers and bones the base lacks follow the nearest bone above them that has a transform."""
        for i, parent in enumerate(self.s.parents):
            if self.donor[i] and np.isnan(self.maps[i, 0, 0]):
                self.maps[i] = self.maps[parent] if parent >= 0 else np.eye(4)
                if parent in self.over:
                    self.over[i] = self.over[parent]
            if self.donor[i] and self.part[i] == "head" and not self.own_head and MOUTH_SKIN.search(self.s.names[i]):
                jaw = self._find(JAW)
                under_jaw = jaw is not None and self._below(i, jaw)
                self.rows[i] = self.rows[jaw if under_jaw else self._find(HEAD)]
            elif not self.rows[i].any():
                self.rows[i] = self.rows[parent] if parent >= 0 else np.eye(len(self.base.names))[0]

    def _move(self):
        fitted = np.einsum("vb,bij->vij", self.dense, self.maps)
        points = _apply(fitted, self.points)
        for i, (start, way, long, extra) in self.over.items():      # only the skin between the ends is stretched
            along = (self.points - start) @ way
            points += (self.dense[:, i] * (along - np.clip(along, 0, long)))[:, None] * extra
        points = points + self._eye_shift(points)
        blend, held = self._fade()
        points = blend[:, None] * points + (1 - blend[:, None]) * _apply(held, self.points)
        return points, blend[:, None, None] * fitted[:, :3, :3] + (1 - blend[:, None, None]) * held[:, :3, :3]

    def _fade(self):
        """Per vertex: how far it follows its part's bend (1) or the body (0), and the body's transform there."""
        blend, held = np.where(self.is_body, 0.0, 1.0), self.held.copy()
        for g, ring in self.rings.items():
            inside = np.flatnonzero((self.group == g) & ~(self.is_body & self.has_own))
            square = ((self.points[inside, None] - self.points[ring][None]) ** 2).sum(2)
            pull = 1 / (square + 1e-14)                          # on the ring itself, exactly the body's transform
            held[inside] = np.einsum("vr,rij->vij", pull / pull.sum(1, keepdims=True), self.held[ring])
            fade = _smooth(np.sqrt(square.min(1)) / self._fade_length(g, self.points[ring]))
            blend[inside] = np.where(self.is_body[inside], 0, fade)
        held[held[:, 3, 3] < 0.5] = np.eye(4)
        return blend, held

    def _groups(self, dense, is_body):
        """Which part each vertex belongs to. Neck and head count as one, since they meet each other."""
        names = sorted({_group(p) for p, d in zip(self.part, self.donor) if d and p})
        per = np.stack([dense[:, [d and _group(p) == g for p, d in zip(self.part, self.donor)]].sum(1) for g in names]
                       + [np.full(len(dense), 1e-6)], axis=1)
        out = np.array(names + [""])[per.argmax(1)]
        lost, known = np.flatnonzero((out == "") & ~is_body), np.flatnonzero((out != "") & ~is_body)
        if len(lost) and len(known):
            out[lost] = out[known[cKDTree(self.points[known]).query(self.points[lost])[1]]]
        return out

    def _fade_length(self, group, ring):
        middle = ring.mean(0)
        radius = np.sqrt(((ring - middle) ** 2).sum(1).mean())
        chain = [i for i in self.chain if _group(self.part[i]) == group]
        neck = [i for i in chain if self.part[i] == "neck"]
        if group == "front" and not neck:                       # a head on the base's own neck
            chain = [i for i in chain if self.s.names[i] == JAW or "_eye_" in self.s.names[i]] or chain
            return max(0.9 * min(np.linalg.norm(self.at[i] - middle) for i in chain), radius / 2)
        joints = self.at[neck or chain]
        way = _unit(joints[-1] - joints[0]) if len(joints) > 1 else np.zeros(3)
        beyond = [np.linalg.norm(j - middle) for j in joints if (j - middle) @ way > radius / 2]
        length = 0.9 * beyond[0] if beyond else 1.5 * radius
        if group == "front":                                    # a short neck must not hold on to the head
            head = self.points[self.dense[:, self._in_part("head")].sum(1) > 0.5]
            length = min(length, max(0.9 * cKDTree(ring).query(head)[0].min(), radius / 4)) if len(head) else length
        return length

    def _eye_shift(self, points):
        if not self.eyes:
            return 0
        jaw = self._find(JAW)
        upper = [i for i in self._in_part("head") if not self._below(i, jaw)]
        pull = np.stack([_smooth((outer - np.linalg.norm(points - at, axis=1)) / (outer - inner))
                         for at, _, inner, outer in self.eyes], axis=1)
        pull /= np.maximum(1, pull.sum(1, keepdims=True))
        return self.dense[:, upper].sum(1, keepdims=True) * (pull @ np.array([gap for _, gap, *_ in self.eyes]))

    def _result(self, points, turns):
        weights = self._soften(self.dense @ self.rows, points)
        best = np.argsort(-weights, axis=1, kind="stable")[:, :5]
        kept = np.take_along_axis(weights, best, 1)
        best, kept = best[:, :4], kept[:, :4] - kept[:, 4:]      # so a bone has faded to nothing where it drops out
        kept /= kept.sum(1, keepdims=True)
        best = np.where(kept > 0, best, 0)
        normals = self._normals(points, turns)
        pieces, start = [], 0
        for p in self.b.pieces:
            here = slice(start, start + len(p.positions))
            start = here.stop
            pieces.append(replace(p, positions=points[here], normals=normals[here], joints=best[here], weights=kept[here]))

        transforms = self.maps.copy()
        for side, eye in zip("lr", self.eyes):
            for i in self._in_part("head"):
                if self.s.names[i].startswith(f"def_{side}_eye"):
                    transforms[i, :3, 3] += eye[1]
        folded = {}
        for i in np.flatnonzero(self.donor & (self.dense.sum(0) > 0)):
            to = self.base.names[int(self.rows[i].argmax())]
            if to != self.s.names[i]:
                folded[self.s.names[i]] = to
        return Bent(pieces, transforms, folded, self.fit)

    def _surface(self):
        """All triangles, and one number per place, so that split vertices count as one surface."""
        start = np.cumsum([0] + [len(p.positions) for p in self.b.pieces])
        triangles = np.concatenate([p.triangles + s for p, s in zip(self.b.pieces, start)])
        return triangles, np.unique(self.points.round(5), axis=0, return_inverse=True)[1].ravel()

    def _soften(self, weights, points):
        """Let the skin around each join move as the base's own skin does there, fading into the donor's own weights.

        Two dinosaurs hang the same skin on different bones. At rest that does not show, but in motion it tears or
        pinches where they meet, and mixing both takes more bones than the four a vertex can have.
        """
        if not self.rings:
            return weights
        triangles, same = self._surface()
        count = same.max() + 1
        place, seam = np.zeros((count, 3)), np.zeros(count)
        place[same] = points
        np.maximum.at(seam, same, np.concatenate([p.seam for p in self.b.pieces]))
        middles, radii = [], []
        for ring in self.rings.values():
            middles.append(points[ring].mean(0))
            radii.append(np.sqrt(((points[ring] - middles[-1]) ** 2).sum(1).mean()))
        weights = seam[same, None] * self._base_weights(points) + (1 - seam[same, None]) * weights
        off = np.linalg.norm(place[:, None] - np.array(middles), axis=2) / radii
        reach = seam * np.array(radii)[np.abs(off - 1).argmin(1)] / 4

        # one step of heat flow over the surface, so the width does not depend on how fine the triangles are
        corners = same[triangles]
        a, b, c = (place[corners[:, k]] for k in range(3))
        area = np.linalg.norm(np.cross(b - a, c - a), axis=1) / 2
        ends = np.concatenate([corners[:, [0, 1]], corners[:, [1, 2]], corners[:, [2, 0]]])
        length = np.maximum(((place[ends[:, 0]] - place[ends[:, 1]]) ** 2).sum(1), 1e-8)
        flow = 2 / 3 * np.tile(area, 3) / length * (reach[ends] ** 2).mean(1)
        real = (ends[:, 0] != ends[:, 1]) & (flow > 0)
        between = coo_matrix((flow[real], ends[real].T), shape=(count, count))
        between = (between + between.T).tocsr()
        mass = np.maximum(np.bincount(corners.ravel(), np.repeat(area / 3, 3), count), 1e-10)
        start = np.zeros((count, weights.shape[1]))
        np.add.at(start, same, weights)
        start /= np.bincount(same)[:, None]
        moving = np.flatnonzero(np.asarray(between.sum(1)).ravel() > 0)
        system = (diags(mass + np.asarray(between.sum(1)).ravel()) - between).tocsc()[moving][:, moving]
        used = start[moving].any(0)
        soft = splu(system).solve(mass[moving, None] * start[np.ix_(moving, used)])
        start[np.ix_(moving, used)] = np.clip(soft, 0, None)
        touched = np.zeros(count, bool)
        touched[moving] = True
        return np.where(touched[same][:, None], start[same], weights)

    def _base_weights(self, points):
        """The bone weights of the base's own skin nearest to each point."""
        skin = [p for p in self.b.base_pieces if p.is_skin]
        at, joints, held = (np.concatenate([getattr(p, k) for p in skin]) for k in ("positions", "joints", "weights"))
        dense = np.zeros((len(at), len(self.base.names)))
        for k in range(joints.shape[1]):
            np.add.at(dense, (np.arange(len(at)), joints[:, k]), held[:, k])
        gap, near = cKDTree(at).query(points, k=6)
        share = 1 / (gap ** 2 + 1e-8)
        return np.einsum("vk,vkb->vb", share / share.sum(1, keepdims=True), dense[near])

    def _normals(self, points, turns):
        """The donors' own normals, turned the way the surface under them turned."""
        triangles, same = self._surface()

        def surface(at):
            a, b, c = (at[triangles[:, k]] for k in range(3))
            face, out = np.cross(b - a, c - a), np.zeros((same.max() + 1, 3))
            for k in range(3):
                np.add.at(out, same[triangles[:, k]], face)
            return _units(out[same])

        inverse = np.linalg.inv(turns)
        carry = lambda v: _units(np.einsum("vji,vj->vi", inverse, v))
        normals = carry(np.concatenate([p.normals for p in self.b.pieces]))
        was, now = carry(surface(self.points)), surface(points)
        axis, cos = np.cross(was, now), (was * now).sum(1, keepdims=True)
        turned = normals * cos + np.cross(axis, normals) + axis * (axis * normals).sum(1, keepdims=True) / (1 + np.maximum(cos, 0))
        return _units(np.where(cos > 0.2, turned, normals))      # where the surface is a crease, leave them be

    # ---- looking things up ----

    def _in_part(self, part):
        return [i for i in np.flatnonzero(self.donor) if self.part[i] == part]

    def _find(self, name):
        return next((i for i in np.flatnonzero(self.donor) if self.s.names[i] == name), None)

    def _above(self, i, nodes):
        i = self.s.parents[i]
        while i >= 0 and i not in nodes:
            i = self.s.parents[i]
        return i if i >= 0 else None

    def _below(self, i, root):
        while i >= 0 and i != root:
            i = self.s.parents[i]
        return i == root

    def _thickness(self, part):
        """The thickness slider of a part, as a factor."""
        return self.b.parts[_kind(part)]["thickness"] / 100

    def _spread(self, toes, otherwise):
        """How much wider the base's toe joints stand than the donor's."""
        if len(toes) < 2:
            return otherwise
        wide = [np.linalg.norm((at - at.mean(0))[:, :2]) for at in (self.at[toes], self.base_at[self.match[toes]])]
        return wide[1] / wide[0]

    def _skin(self, skeleton, pieces, part):
        return _weighted_points(pieces, [i for i, p in enumerate(_parts(skeleton)) if p == part])

    def _sole(self, skeleton, pieces, foot):
        inside = np.zeros(len(skeleton.names), bool)
        for i, parent in enumerate(skeleton.parents):
            inside[i] = i == foot or (parent >= 0 and inside[parent])
        points = _weighted_points(pieces, np.flatnonzero(inside))
        return points[:, 2].min() if len(points) else None

    def _reach(self, part, root):
        points = self._skin(self.s, self.b.pieces, part)
        return np.linalg.norm(points - self.at[self._find(root)], axis=1).max()

    def _base_reach(self, _, part, root):
        points = self._skin(self.base, self.b.base_pieces, part)
        return np.linalg.norm(points - self.base_at[self.base.names.index(root)], axis=1).max()


def _parts(skeleton):
    """Per bone, the part it belongs to: neck, head, tail, left arm and so on, or None for the body."""
    patterns = {}
    for part, pattern in ROOTS.items():
        for side in ("left", "right") if "{side}" in part else ("",):
            patterns[part.replace("{side}", side)] = re.compile(pattern.replace("{s}", side[:1]))
    out = []
    for name, parent in zip(skeleton.names, skeleton.parents):
        own = next((part for part, p in patterns.items() if p.fullmatch(name)), None)
        out.append(own or (out[parent] if parent >= 0 else None))
    return out


def _kind(part):
    """The name a hybrid has for a part: it swaps arms and legs in pairs."""
    return {"arm": "arms", "leg": "legs"}.get(part.split()[-1], part) if part else None


def _group(part):
    return "front" if part in ("neck", "head") else part


def _weighted_points(pieces, bones):
    return np.concatenate([p.positions[(p.weights * np.isin(p.joints, bones)).sum(1) > 0.5] for p in pieces])


def _snout(skeleton, pieces, half):
    """The front end of the upper head or the chin, from the skin itself."""
    names, parents = skeleton.names, skeleton.parents
    under = {root: np.zeros(len(names), bool) for root in (HEAD, JAW, "def_c_tongue1_joint")}
    for root, inside in under.items():
        for i, parent in enumerate(parents):
            inside[i] = names[i] == root or (parent >= 0 and inside[parent])
    bones = under[JAW] & ~under["def_c_tongue1_joint"] if half == "Lwr" else under[HEAD] & ~under[JAW]
    points = _weighted_points(pieces, np.flatnonzero(bones))
    return points[np.argsort(points[:, 1])[:5]].mean(0)


def _tip(joints, skin):
    """Where a tail ends: as far as its skin goes past the last joint, straight on."""
    way = _unit(joints[-1] - joints[-2]) if len(joints) > 1 else np.array([0, 1.0, 0])
    return joints[-1] + way * max(((skin - joints[-1]) @ way).max(), 0.01)


def _segment(start, end, goal, goal_end, thick):
    """Takes one line to another: turned the short way, stretched along itself, resized across. Also returns the stretch."""
    a, t = end - start, goal_end - goal
    length = np.linalg.norm(t) / np.linalg.norm(a)
    a, t = _unit(a), _unit(t)
    return _about(start, goal, _turn(a, t) @ (thick * np.eye(3) + (length - thick) * np.outer(a, a))), float(length)


def _turn(a, b):
    """The smallest rotation from one unit vector to another."""
    axis, cos = np.cross(a, b), a @ b
    if cos < -0.9999:
        raise ValueError("A bone of the part points the opposite way on the base.")
    k = np.array([[0, -axis[2], axis[1]], [axis[2], 0, -axis[0]], [-axis[1], axis[0], 0]])
    return np.eye(3) + k + k @ k / (1 + cos)


def _pitch(angle):
    """Nose up by this angle, for a dinosaur looking along -Y."""
    cos, sin = np.cos(angle), np.sin(angle)
    return np.array([[1, 0, 0], [0, cos, sin], [0, -sin, cos]])


def _plane(v):
    """Forward and up as one complex number."""
    return -v[:, 1] + 1j * v[:, 2]


def _about(point, goal, linear):
    out = np.eye(4)
    out[:3, :3], out[:3, 3] = linear, goal - linear @ point
    return out


def _apply(maps, points):
    if maps.ndim == 2:
        return maps[:3, :3] @ points + maps[:3, 3]
    return np.einsum("vij,vj->vi", maps[:, :3, :3], points) + maps[:, :3, 3]


def _rotation_of(m):
    u, _, v = np.linalg.svd(m[:3, :3])
    return u @ v


def _lengths(points):
    return np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(points, axis=0), axis=1))])


def _unit(v):
    return v / max(np.linalg.norm(v), 1e-12)


def _units(v):
    return v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-12)


def _smooth(x):
    x = np.clip(x, 0, 1)
    return x * x * (3 - 2 * x)
