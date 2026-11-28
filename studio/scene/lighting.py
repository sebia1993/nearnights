"""Deterministic studio, neon, daylight-style and backlight setups."""
import bpy
from mathutils import Vector
from .materials import linear_rgb

LIGHT_MARKER = "nn_scene_light"
# Coordinates are relative to subject bounds and energy scales with size.
PRESETS = {
    "studio": (("AREA", (4,-4,6), 1000, 5, "#FFF3DF"),
               ("AREA", (-4,-1,3), 550, 4, "#DFEBFF"),
               ("AREA", (1,4,5), 800, 3, "#FFFFFF")),
    "neon": (("AREA", (3,-4,5), 800, 4, "#F4F7FF"),
             ("AREA", (-3,3,3), 1200, 3, "emission"),
             ("AREA", (4,3,1), 500, 2, "emission")),
    "natural": (("SUN", (-3,-4,6), 2.5, 0.12, "#FFF0D6"),
                ("AREA", (1,3,5), 450, 6, "#DDEBFF")),
    "backlight": (("AREA", (0,5,5), 1700, 4, "#FFFFFF"),
                  ("AREA", (3,-4,3), 250, 5, "#DDEBFF")),
}


def apply_lighting(scene, spec) -> None:
    if spec.lighting not in PRESETS:
        raise ValueError("Unsupported lighting")
    for obj in list(scene.objects):
        if obj.get(LIGHT_MARKER):
            bpy.data.objects.remove(obj, do_unlink=True)
    bpy.context.view_layer.update()
    points = [o.matrix_world @ Vector(p) for o in scene.objects
              if o.type == "MESH" and not o.get("nn_studio_floor") for p in o.bound_box]
    target = sum(points, Vector((0,0,0)))/len(points) if points else Vector((0,0,0))
    scale = max(1.0, max(((p-target).length for p in points), default=1.0)/2.0)
    for i, (kind, offset, energy, size, color) in enumerate(PRESETS[spec.lighting]):
        data = bpy.data.lights.new("NN Light "+str(i+1), kind)
        obj = bpy.data.objects.new(data.name, data)
        scene.collection.objects.link(obj)
        obj[LIGHT_MARKER] = True
        obj.location = target + Vector(offset)*scale
        obj.rotation_euler = (target-obj.location).to_track_quat("-Z","Y").to_euler()
        data.color = linear_rgb(spec.emission_color if color == "emission" else color)
        data.energy = energy if kind == "SUN" else energy*scale*scale
        if kind == "SUN":
            data.angle = size
        else:
            data.shape = "DISK"
            data.size = size*scale
