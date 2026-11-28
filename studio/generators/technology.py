"""Adapt the original, immutable V3 scene using validated parameters only."""
import math
import random
import runpy
from pathlib import Path
import bpy
from mathutils import Matrix, Vector
from studio.scene.materials import linear_rgb, MATERIALS
from .common import finish_scene

# Fixed application-owned path. No value from SceneSpec is a path or code.
V3 = Path(__file__).resolve().parents[2] / "blender" / "ai-chip" / "blender_blue_neon_ai_chip_v3.py"


def _shader(material):
    return next(n for n in material.node_tree.nodes if n.type == "BSDF_PRINCIPLED")


def build(spec):
    namespace = runpy.run_path(str(V3))
    scene = namespace["scene"]
    bpy.context.view_layer.update()
    # Work with this invocation's data references, not global name lookups.
    board = namespace["pcb"]
    frame = namespace["metal"]
    rgb = linear_rgb(spec.object_color)
    frame.diffuse_color = (*rgb, 1.0)
    shader = _shader(frame)
    metal, rough, transmission, ior = MATERIALS[spec.material]
    shader.inputs["Base Color"].default_value = (*rgb, 1.0)
    shader.inputs["Metallic"].default_value = metal
    shader.inputs["Roughness"].default_value = rough
    shader.inputs["Transmission Weight"].default_value = transmission
    shader.inputs["IOR"].default_value = ior
    background = linear_rgb(spec.background_color)
    board.diffuse_color = (*background, 1.0)
    _shader(board).inputs["Base Color"].default_value = (*background, 1.0)
    emission = linear_rgb(spec.emission_color)
    rng = random.Random(spec.seed)
    for key in ("cyan", "blue"):
        mat = namespace[key]
        node = _shader(mat)
        node.inputs["Base Color"].default_value = (*tuple(c * 0.22 for c in emission), 1.0)
        node.inputs["Emission Color"].default_value = (*emission, 1.0)
        strength = 2.3 if key == "cyan" else 0.7
        if spec.vary:
            strength *= rng.uniform(0.9, 1.1)
        node.inputs["Emission Strength"].default_value = strength
    # Transform connected chip, contacts, routes and nearby electronics together.
    # The PCB remains the surrounding surface; XY scale is confined to its size
    # by expanding the PCB when the requested object is large.
    center = Vector((namespace["CX"], namespace["CY"], 0.0))
    transform = (Matrix.Translation(center) @
                 Matrix.Rotation(math.radians(spec.rotation_deg), 4, "Z") @
                 Matrix.Diagonal((spec.object_scale, spec.object_scale, spec.object_scale, 1.0)) @
                 Matrix.Translation(-center))
    for key in ("chip_col", "pin_col", "trace_col", "component_col"):
        for obj in namespace[key].objects:
            obj.matrix_world = transform @ obj.matrix_world
    pcb_obj = next(o for o in namespace["board_col"].objects if o.name.startswith("PCB base"))
    if spec.object_scale > 1:
        pcb_obj.scale.x *= spec.object_scale
        pcb_obj.scale.y *= spec.object_scale
    # The original lights are not combined with the selected shared preset.
    for obj in list(scene.objects):
        if obj.type == "LIGHT":
            bpy.data.objects.remove(obj, do_unlink=True)
    subject = next(o for o in namespace["chip_col"].objects if o.name.startswith("Processor interposer"))
    subject["nn_subject"] = True
    return finish_scene(scene, spec, [subject])
