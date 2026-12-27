"""Building Blender objects from a bundle. Runs inside Blender."""
import importlib
import logging
import math
import sys
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Matrix

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from core import places                                          # noqa: E402
sys.path.insert(0, str(places.cobra()))
CARDS = "UV1"           # the UV map for the pictures of single feathers, as cobra-tools calls the game's second one

from plugin.modules_import.armature import fix_bone_lengths      # noqa: E402  cobra-tools
from plugin.utils.blender_util import bone_name_for_ovl          # noqa: E402
from plugin.utils.transforms import Corrector                    # noqa: E402


def cobra_addon():
    """Start our own cobra-tools as an add-on, so that none has to be installed in Blender."""
    folder = places.cobra()
    sys.path.insert(0, str(folder.parent))
    importlib.import_module(folder.name).register()


def empty_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def make_armature(name, skeleton):
    """The skeleton as cobra-tools' import_armature would build it, but with the game's own bone names."""
    data = bpy.data.armatures.new(name)
    data.display_type = "STICK"
    rig = bpy.data.objects.new(name, data)
    rig.show_in_front = True
    bpy.context.scene.collection.objects.link(rig)
    bpy.context.view_layer.objects.active = rig
    corrector = Corrector(False)
    names, z_axes = [], []
    bpy.ops.object.mode_set(mode="EDIT")
    for bone_name, parent, world in zip(skeleton.names, skeleton.parents, skeleton.world()):
        bone = data.edit_bones.new(bone_name)
        names.append(bone.name)                 # Blender may have shortened it or made it unique
        if parent >= 0:
            bone.parent = data.edit_bones[names[parent]]
        bind = corrector.to_blender(Matrix(world.tolist()))
        turn = bind.to_3x3().normalized()
        tail, roll = bpy.types.Bone.AxisRollFromMatrix(turn)
        bone.head = bind.to_translation()
        bone.tail = bone.head + tail
        bone.roll = roll
        z_axes.append(turn[2].copy())
    fix_bone_lengths(data)
    bpy.ops.object.mode_set(mode="OBJECT")      # wrong rolls only show after leaving edit mode once
    bpy.ops.object.mode_set(mode="EDIT")
    for bone_name, z in zip(names, z_axes):
        bone = data.edit_bones[bone_name]
        if bone.matrix.to_3x3()[2].angle(z) > 1e-4:
            bone.align_roll(z)
    bpy.ops.object.mode_set(mode="OBJECT")
    for i, bone_name in enumerate(names):
        rig.pose.bones[bone_name]["index"] = i
    return rig


def game_names(rig):
    """The rig's bones in the game's order and by the game's names: cobra-tools shows def_l_x as def_x.L."""
    return [bone_name_for_ovl(b.name) for b in sorted(rig.pose.bones, key=lambda b: b["index"])]


def make_mesh(name, pieces, rig, materials, on_rig=None):
    """One welded, skinned mesh in quads. materials: (list of materials, one index into it per piece).
    on_rig: the same pieces bent onto the game's rig. Where each vertex is there is kept as an attribute, for combine."""
    start = np.cumsum([0] + [len(p.positions) for p in pieces])
    all_of = lambda what: np.concatenate([getattr(p, what) for p in pieces])
    positions, joints, weights = all_of("positions"), all_of("joints"), all_of("weights")
    triangles = np.concatenate([p.triangles + s for p, s in zip(pieces, start)])
    first, group = _weld(positions, joints, weights, triangles)
    materials, of_piece = materials
    of_triangle = np.repeat(of_piece, [len(p.triangles) for p in pieces]).astype(np.int32)
    uvs, normals, seams = all_of("uvs") * [1, -1] + [0, 1], all_of("normals"), all_of("seam")      # Blender counts V upwards
    cards = None
    if any(p.cards is not None for p in pieces):
        cards = np.concatenate([np.zeros_like(p.uvs) if p.cards is None else p.cards for p in pieces]) * [1, -1] + [0, 1]
    faces, of_face, cuts = _quads(positions[first], group, triangles, uvs if cards is None else np.hstack([uvs, cards]), normals, seams, of_triangle)
    corners = np.concatenate(faces)

    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(positions[first], [], [group[f].tolist() for f in faces])
    for m in materials:
        mesh.materials.append(m)
    mesh.polygons.foreach_set("material_index", of_face)
    mesh.polygons.foreach_set("use_smooth", np.ones(len(faces), bool))
    mesh.edges.foreach_set("use_seam", [e.key in cuts for e in mesh.edges])
    mesh.uv_layers.new(name="UV0").uv.foreach_set("vector", uvs[corners].astype(np.float32).ravel())
    if cards is not None:
        mesh.uv_layers.new(name=CARDS, do_init=False).uv.foreach_set("vector", cards[corners].astype(np.float32).ravel())
    seam = mesh.attributes.new("seam", "FLOAT", "POINT")
    seam.data.foreach_set("value", seams[first].astype(np.float32))
    if on_rig is not None:
        there = np.concatenate([p.positions for p in on_rig])[first]
        mesh.attributes.new("on_rig", "FLOAT_VECTOR", "POINT").data.foreach_set("vector", there.astype(np.float32).ravel())
    mesh.normals_split_custom_set(normals[corners].tolist())
    if mesh.validate():
        logging.warning("Blender dropped broken faces from %s", name)

    ob = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(ob)
    bones = sorted(rig.pose.bones, key=lambda b: b["index"])
    joints, weights = joints[first], weights[first]
    for i, bone in enumerate(bones):
        groups = ob.vertex_groups.new(name=bone.name)
        for column in range(joints.shape[1]):
            for v in np.flatnonzero((joints[:, column] == i) & (weights[:, column] > 0)):
                groups.add([int(v)], float(weights[v, column]), "ADD")
    ob.parent = rig
    ob.modifiers.new("Armature", "ARMATURE").object = rig
    return ob


def _quads(points, group, triangles, uvs, normals, seams, material):
    """Pairs triangles into quads again. The game only stores triangles, so this is a good guess, as cobra-tools makes it.

    Blender proposes the pairs. A pair must share UVs, normals and material along its common edge and stay off the
    stitched joins, and the quad starts at that edge, so it is drawn as the very same two triangles.
    Returns the faces as corner numbers, their materials, and the edges where the UVs are cut.
    """
    welded = group[triangles]
    sides, cuts, apart = {}, set(), set()
    for t, corners in enumerate(triangles):
        for k in range(3):
            a, b = corners[k], corners[(k + 1) % 3]
            sides.setdefault(tuple(sorted((int(group[a]), int(group[b])))), []).append((t, a, b))
    for edge, users in sides.items():
        if len(users) != 2:
            continue
        (t, a, b), (u, d, c) = users
        if group[a] != group[c]:                                    # the two faces look opposite ways
            apart.add(edge)
            continue
        if material[t] != material[u] or max(np.abs(uvs[a] - uvs[c]).max(), np.abs(uvs[b] - uvs[d]).max()) > 1e-5:
            cuts.add(edge)
        elif min(normals[a] @ normals[c], normals[b] @ normals[d]) < 0.9999:
            apart.add(edge)

    blocked = cuts | apart
    on_ring = seams[triangles].max(1) > 0.999
    bm = bmesh.new()
    verts = [bm.verts.new(p) for p in points]
    bm.verts.index_update()
    made = [bm.faces.new([verts[v] for v in corners]) for corners in welded]
    bm.normal_update()                                              # a new face has none, and the angle check needs them
    for e in bm.edges:
        e.seam = tuple(sorted(v.index for v in e.verts)) in blocked
    bmesh.ops.join_triangles(bm, faces=[f for f, ring in zip(made, on_ring) if not ring], cmp_seam=True,
                             angle_face_threshold=math.radians(40), angle_shape_threshold=math.radians(40), topology_influence=1)
    pairs = [[v.index for v in f.verts] for f in bm.faces if len(f.verts) == 4]
    bm.free()

    numbers = {frozenset(corners): t for t, corners in enumerate(welded.tolist())}
    faces, of_face, used = [], [], np.zeros(len(triangles), bool)
    for a, b, c, d in pairs:
        for one, other in (((a, b, c), (a, c, d)), ((b, c, d), (b, d, a))):
            t, u = numbers.get(frozenset(one)), numbers.get(frozenset(other))
            if t is None or u is None or used[t] or used[u]:
                continue
            start, end = one[0], one[2]                             # the original edge between the two
            corner = {int(group[k]): k for k in triangles[t]}
            tip = next(k for k in triangles[u] if group[k] not in (start, end))
            faces.append(np.array([corner[start], corner[one[1]], corner[end], tip]))
            of_face.append(material[t])
            used[[t, u]] = True
            break
    faces += list(triangles[~used])
    return faces, np.concatenate([np.array(of_face, np.int32), material[~used]]), cuts


def _weld(positions, joints, weights, triangles):
    """Vertices that share a place and weights become one, except where that would make two faces the same."""
    order = np.argsort(np.where(weights > 0, joints, 1 << 20), axis=1, kind="stable")
    key = np.concatenate([positions.round(6), np.take_along_axis(np.where(weights > 0, joints, 0), order, 1),
                          np.take_along_axis(weights, order, 1).round(4)], axis=1)
    _, first, group = np.unique(key, axis=0, return_index=True, return_inverse=True)
    group = group.ravel()
    faces = np.sort(group[triangles], axis=1)
    _, kept, same = np.unique(faces, axis=0, return_index=True, return_inverse=True)
    flat = (faces[:, 0] == faces[:, 1]) | (faces[:, 1] == faces[:, 2])
    loose = np.unique(triangles[(kept[same.ravel()] != np.arange(len(faces))) | flat])
    group[loose] = len(first) + np.arange(len(loose))
    return _tidy(np.concatenate([first, loose]), group)


def _tidy(first, group):
    """Drop vertices nothing uses any more."""
    used, group = np.unique(group, return_inverse=True)
    return first[used], group.ravel()


def make_materials(pieces, labels, textures, painted, plain, coats):
    """One material per dinosaur, and one for each kind of feathers. textures: per source {"diffuse", "normal", "ao"} paths or None. coats: what
    is known about pieces that are not skin, {"source", "material", "colour", "painted", "cards"}. Returns what make_mesh takes."""
    materials, slot_of, of_piece = [], {}, []
    coats = {(c["source"], c["material"]): c for c in coats}
    for p in pieces:
        key = p.source if p.is_skin else (p.source, p.material)
        if key not in slot_of:
            slot_of[key] = len(materials)
            materials.append(skin(labels[p.source], textures[p.source], painted[p.source]) if p.is_skin
                             else _coat(p.material, coats[key]) if key in coats else _plain(p.material, plain))
        of_piece.append(slot_of[key])
    return materials, of_piece


def plain_materials(pieces, colour, name="Plain"):
    return [_plain(name, colour)], [0] * len(pieces)


def _plain(name, colour):
    material, _, shader = _new(name)
    linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in (v / 255 for v in colour)]
    shader.inputs["Base Color"].default_value = (*linear, 1)
    return material


def _coat(name, files):
    material, nodes, shader = _new(name)
    links = material.node_tree.links
    links.new(_image(nodes, files["colour"], "Diffuse", (-700, 300), colour=True).outputs["Color"], shader.inputs["Base Color"])
    _image(nodes, files["painted"], "Hybrid colour", (-700, 600), colour=True)
    if files["cards"]:
        cards = _image(nodes, files["cards"], "Cards", (-700, 0), colour=True)
        place = nodes.new("ShaderNodeUVMap")
        place.uv_map, place.location = CARDS, (-950, 0)
        links.new(place.outputs["UV"], cards.inputs["Vector"])
        links.new(cards.outputs["Alpha"], shader.inputs["Alpha"])
        _put_over(material, "Cards", "OVERLAY")         # as the game does it
    return material


def skin(name, files, painted):
    material, nodes, shader = _new(name)
    material["chimera_source"] = name               # stays when Blender or the user renames it
    links = material.node_tree.links
    diffuse = _image(nodes, files["diffuse"], "Diffuse", (-700, 300), colour=True)
    links.new(diffuse.outputs["Color"], shader.inputs["Base Color"])
    if files.get("normal"):
        image = _image(nodes, files["normal"], "Normal", (-700, -300))
        normal = nodes.new("ShaderNodeNormalMap")       # the game's green points up, as Blender's does
        normal.location = (-300, -300)
        links.new(image.outputs["Color"], normal.inputs["Color"])
        links.new(normal.outputs["Normal"], shader.inputs["Normal"])
    if files.get("ao"):
        _image(nodes, files["ao"], "AO", (-700, 0))
        _put_over(material, "AO", "MULTIPLY")
    if painted:
        _image(nodes, painted, "Hybrid colour", (-700, 600), colour=True)
    return material


def _put_over(material, picture, how):
    nodes, links = material.node_tree.nodes, material.node_tree.links
    mix = nodes.new("ShaderNodeMix")
    mix.data_type, mix.blend_type, mix.location = "RGBA", how, (-300, 300)
    mix.inputs["Factor"].default_value = 1
    colours = [s for s in mix.inputs if s.type == "RGBA"]
    links.new(nodes["Diffuse"].outputs["Color"], colours[0])
    links.new(nodes[picture].outputs["Color"], colours[1])
    links.new(next(s for s in mix.outputs if s.type == "RGBA"), nodes["Principled BSDF"].inputs["Base Color"])


def write_fbx(path):
    """With the colours as plain pictures while it is written: the format has no mixing, and can't say that a picture belongs on the second UV map."""
    before = []
    for material in bpy.data.materials:
        nodes = material.node_tree.nodes if material.use_nodes else {}
        if "Diffuse" in nodes and "Principled BSDF" in nodes and nodes["Principled BSDF"].inputs["Base Color"].is_linked:
            links, shader = material.node_tree.links, nodes["Principled BSDF"]
            for link in [*shader.inputs["Base Color"].links, *shader.inputs["Alpha"].links]:
                before.append((links, link.from_socket, link.to_socket))
                links.remove(link)
            links.new(nodes["Diffuse"].outputs["Color"], shader.inputs["Base Color"])
    bpy.ops.export_scene.fbx(filepath=path, object_types={"ARMATURE", "MESH"}, add_leaf_bones=False, bake_anim=False,
                             primary_bone_axis="Y", secondary_bone_axis="X", path_mode="RELATIVE", use_tspace=True)
    for links, start, end in before:
        links.new(start, end)


def _new(name):
    material = bpy.data.materials.new(name)
    material.use_nodes = True
    nodes = material.node_tree.nodes
    shader = nodes["Principled BSDF"]
    shader.inputs["Roughness"].default_value = 0.7
    return material, nodes, shader


def _image(nodes, path, name, location, colour=False):
    node = nodes.new("ShaderNodeTexImage")
    node.name = node.label = name
    node.location = location
    node.image = bpy.data.images.load(str(path), check_existing=True)
    node.image.colorspace_settings.name = "sRGB" if colour else "Non-Color"
    return node
