"""One pose for checking how skin moves: jaw open, knees and elbows bent, shoulder blades turned, neck and tail curved."""
import re

import numpy as np

TURNS = ((r"def_c_jaw_joint", "X", 25), (r"def_[lr]_(rearLegLwr|legLwr)_joint", "X", 30),
         (r"def_[lr]_(frontLegLwr|armLwr)_joint", "X", -30), (r"def_[lr]_clavicle_joint", "X", 10),
         (r"def_c_neck\d+_joint", "X", -10), (r"def_c_tail\d+_joint", "Z", 10))


def turn_of(bone):
    """(axis, degrees) for a bone by its name in the game, or None."""
    return next(((axis, degrees) for pattern, axis, degrees in TURNS if re.fullmatch(pattern, bone)), None)


def posed(pieces, skeleton):
    """Where the pose takes every vertex. The same as Blender's armature modifier, without Blender."""
    maps = []
    for name, parent, head in zip(skeleton.names, skeleton.parents, skeleton.heads()):
        own, turn = np.eye(4), turn_of(name)
        if turn:
            c, s = np.cos(np.radians(turn[1])), np.sin(np.radians(turn[1]))
            own[:3, :3] = [[1, 0, 0], [0, c, -s], [0, s, c]] if turn[0] == "X" else [[c, -s, 0], [s, c, 0], [0, 0, 1]]
            own[:3, 3] = head - own[:3, :3] @ head
        maps.append(maps[parent] @ own if parent >= 0 else own)
    maps = np.array(maps)
    return np.concatenate([np.einsum("vk,vkij,vj->vi", p.weights, maps[p.joints], np.c_[p.positions, np.ones(len(p.positions))])[:, :3]
                           for p in pieces])
