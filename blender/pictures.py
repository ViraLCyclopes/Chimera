"""Light, camera, ground and a test pose, for the pictures. Runs inside Blender."""
import math

import bpy
import numpy as np
from mathutils import Matrix, Vector
from scene import bone_name_for_ovl, plain_materials

from core.testpose import turn_of


def studio():
    world = bpy.data.worlds.new("Studio")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs["Color"].default_value = (0.55, 0.6, 0.68, 1)
    world.node_tree.nodes["Background"].inputs["Strength"].default_value = 0.6
    scene = bpy.context.scene
    scene.world = world
    for strength, turn in ((3, (50, 0, 40)), (1, (60, 0, -120))):
        light = bpy.data.objects.new("Sun", bpy.data.lights.new("Sun", "SUN"))
        light.data.energy = strength
        light.rotation_euler = [math.radians(a) for a in turn]
        scene.collection.objects.link(light)
    camera = bpy.data.objects.new("Camera", bpy.data.cameras.new("Camera"))
    camera.data.type, camera.data.clip_end = "ORTHO", 500
    scene.collection.objects.link(camera)
    scene.camera = camera
    ground = bpy.data.meshes.new("Ground")
    ground.from_pydata([(-200, -200, 0), (200, -200, 0), (200, 200, 0), (-200, 200, 0)], [], [(0, 1, 2, 3)])
    ground.materials.append(plain_materials([None], (110, 113, 120), "Ground")[0][0])
    scene.collection.objects.link(bpy.data.objects.new("Ground", ground))
    scene.render.engine = "CYCLES"          # EEVEE draws false shadows on parts this small, such as eyelids
    scene.cycles.samples = 48
    scene.cycles.use_denoising = False
    cards = bpy.context.preferences.addons["cycles"].preferences
    for kind in ("OPTIX", "CUDA", "HIP", "ONEAPI"):     # much faster than the processor, same picture
        try:
            cards.compute_device_type = kind
        except TypeError:                               # this Blender was built without it
            continue
        cards.get_devices()
        if any(d.type == kind for d in cards.devices):
            for d in cards.devices:
                d.use = d.type == kind
            scene.cycles.device = "GPU"
            break
    scene.view_settings.view_transform = "Standard"


def across(look):
    """What is to the right in a picture taken along this direction."""
    look = Vector(look).normalized()
    return (look.to_track_quat("-Z", "Y") @ Vector((1, 0, 0))).normalized()


def shoot(path, look, points, size, margin=1.06):
    """One picture along a direction, wide enough for all these points."""
    camera, render = bpy.context.scene.camera, bpy.context.scene.render
    look = Vector(look).normalized()
    turn = look.to_track_quat("-Z", "Y")
    axes = np.array(turn.to_matrix())
    flat = np.asarray(points) @ axes
    low, high = flat.min(0), flat.max(0)
    middle = axes @ ((low + high) / 2)
    camera.rotation_euler = turn.to_euler()
    camera.location = Vector(middle) - look * 100
    camera.data.ortho_scale = margin * max(high[0] - low[0], (high[1] - low[1]) * size[0] / size[1])
    render.resolution_x, render.resolution_y = size
    render.filepath = str(path)
    bpy.ops.render.render(write_still=True)


def pose(rig):
    """The test pose of core/testpose.py, on a rig in Blender."""
    for bone in rig.pose.bones:
        for constraint in bone.constraints:     # cobra-tools' foot IK would pull the legs back
            constraint.mute = True
        turn = turn_of(bone_name_for_ovl(bone.name))
        if turn:
            rest = bone.bone.matrix_local.to_3x3()
            bone.matrix_basis = (rest.inverted() @ Matrix.Rotation(math.radians(turn[1]), 3, turn[0]) @ rest).to_4x4()
