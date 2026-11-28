"""Procedural geometric stock scenes."""
import math
import random
from studio.scene.materials import make_material
from studio.scene.primitives import add_primitive
from .common import new_scene, finish_scene


def build(spec):
    scene = new_scene("NN Abstract")
    material = make_material("NN Abstract Material", spec.object_color, spec.material)
    rng = random.Random(spec.seed)
    columns = math.ceil(math.sqrt(spec.object_count))
    rows = math.ceil(spec.object_count / columns)
    spacing = 3.8 * spec.object_scale
    objects = []
    for i in range(spec.object_count):
        row, col = divmod(i, columns)
        in_row = min(columns, spec.object_count - row * columns)
        x = (col - (in_row - 1) / 2) * spacing
        y = (row - (rows - 1) / 2) * spacing
        if spec.vary:
            x += rng.uniform(-0.12, 0.12) * spec.object_scale
            y += rng.uniform(-0.12, 0.12) * spec.object_scale
        obj = add_primitive(scene, spec.object_kind, f"NN Shape {i+1:02d}",
                            (x, y, spec.object_scale), spec.object_scale, material)
        obj.rotation_euler.z = math.radians(spec.rotation_deg)
        obj["nn_subject"] = True
        objects.append(obj)
    return finish_scene(scene, spec, objects)
