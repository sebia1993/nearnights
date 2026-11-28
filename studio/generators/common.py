"""Utilities shared by the three trusted generators."""
import bpy
from mathutils import Vector
from studio.scene.camera import apply_camera
from studio.scene.composition import apply_background
from studio.scene.lighting import apply_lighting


def new_scene(name):
    scene = bpy.data.scenes.new(name)
    if bpy.context.window is None:
        raise RuntimeError("Blender requires an active scene context")
    bpy.context.window.scene = scene
    return scene


def bounds_for(objects):
    bpy.context.view_layer.update()
    points = tuple(obj.matrix_world @ Vector(corner)
                   for obj in objects for corner in obj.bound_box)
    if not points:
        raise ValueError("Generator requires a foreground subject")
    return points


def finish_scene(scene, spec, subjects):
    bounds = bounds_for(subjects)
    apply_background(scene, spec)
    apply_lighting(scene, spec)
    # Styles are bounded lighting treatments, not alternative object/color choices.
    factor = {"neutral": 1.0, "minimal": 0.8, "futuristic": 1.15,
              "realistic": 1.0, "luxury": 1.25}[spec.style]
    for obj in scene.objects:
        if obj.get("nn_scene_light"):
            obj.data.energy *= factor
    apply_camera(scene, spec, bounds)
    scene.render.engine = "CYCLES"
    scene.cycles.samples = spec.samples
    scene.cycles.use_denoising = True
    scene.cycles.seed = spec.seed % 2147483647
    scene.render.film_transparent = False
    scene.render.image_settings.file_format = spec.image_format
    scene.render.image_settings.color_mode = "RGB"
    if spec.image_format == "JPEG":
        scene.render.image_settings.quality = 95
    bpy.context.view_layer.update()
    return scene
