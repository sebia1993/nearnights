"""Product-display backgrounds, with no fabricated branded products."""
import math
from studio.scene.materials import make_material
from studio.scene.primitives import add_primitive
from .common import new_scene, finish_scene


def build(spec):
    scene = new_scene("NN Product Background")
    material = make_material("NN Podium Material", spec.object_color, spec.material)
    primitive = {"round_podium": "cylinder", "square_podium": "cube"}[spec.object_kind]
    columns = math.ceil(math.sqrt(spec.object_count))
    rows = math.ceil(spec.object_count / columns)
    size = spec.object_scale
    spacing = 3.6 * size
    objects = []
    for i in range(spec.object_count):
        row, col = divmod(i, columns)
        in_row = min(columns, spec.object_count - row * columns)
        height = size * (0.7 if spec.object_count == 1 else 0.55 + 0.15 * (i % 3))
        x = (col - (in_row - 1) / 2) * spacing
        y = (row - (rows - 1) / 2) * spacing
        obj = add_primitive(scene, primitive, f"NN Podium {i+1:02d}",
                            (x, y, height / 2), size, material)
        obj.scale.z = height / (2 * size)
        obj.rotation_euler.z = math.radians(spec.rotation_deg)
        obj["nn_subject"] = True
        objects.append(obj)
    return finish_scene(scene, spec, objects)
