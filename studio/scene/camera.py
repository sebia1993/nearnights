"""Aspect-ratio-aware orthographic composition with reserved copy space."""
import bpy
from mathutils import Vector

VIEWS = {
    "front": (0.0, -1.0, 0.0),
    "side": (1.0, 0.0, 0.0),
    "top": (0.0, 0.0, 1.0),
    "isometric": (1.0, -1.0, 0.8),
}


def apply_camera(scene, spec, bounds) -> None:
    points = tuple(Vector(p) for p in bounds)
    if not points:
        raise ValueError("Camera requires subject world-space bounds")
    if spec.camera not in VIEWS or spec.subject_position not in ("left", "center", "right"):
        raise ValueError("Unsupported camera or composition")
    if spec.copy_space not in ("none", "left", "right"):
        raise ValueError("Unsupported copy space")
    if spec.copy_space != "none" and spec.subject_position == spec.copy_space:
        raise ValueError("Subject conflicts with copy space")
    scene.render.resolution_x = spec.width
    scene.render.resolution_y = spec.height
    scene.render.resolution_percentage = spec.percent
    scene.render.pixel_aspect_x = scene.render.pixel_aspect_y = 1.0
    camera = scene.camera
    if camera is None:
        camera = bpy.data.objects.new("NN Camera", bpy.data.cameras.new("NN Camera"))
        scene.collection.objects.link(camera)
        scene.camera = camera
    camera.data.type = "ORTHO"
    camera.data.sensor_fit = "AUTO"
    camera.data.shift_x = camera.data.shift_y = 0.0
    camera.data.ortho_scale = 1.0
    camera.data.dof.use_dof = False
    direction = Vector(VIEWS[spec.camera]).normalized()
    rotation = (-direction).to_track_quat("-Z", "Y")
    right = rotation @ Vector((1, 0, 0))
    up = rotation @ Vector((0, 1, 0))
    center = sum(points, Vector((0,0,0))) / len(points)
    relative = [p-center for p in points]
    xs = [p.dot(right) for p in relative]
    ys = [p.dot(up) for p in relative]
    span_x = max(xs)-min(xs)
    span_y = max(ys)-min(ys)
    # Blender's frame uses the longer sensor dimension for AUTO.
    # Measure the actual frame rather than assuming portrait and landscape
    # share the same horizontal orthographic scale.
    frame = camera.data.view_frame(scene=scene)
    frame_w = max(p.x for p in frame)-min(p.x for p in frame)
    frame_h = max(p.y for p in frame)-min(p.y for p in frame)
    target = {"left":0.26, "center":0.5, "right":0.74}[spec.subject_position]
    usable_w = 0.40 if spec.subject_position != "center" else 0.84
    scale = max(span_x/(usable_w*frame_w), span_y/(0.84*frame_h), 0.1)
    camera.data.ortho_scale = scale
    camera.rotation_mode = "QUATERNION"
    camera.rotation_quaternion = rotation
    x_offset = (min(xs)+max(xs))/2 - (target-0.5)*frame_w*scale
    y_offset = (min(ys)+max(ys))/2
    radius = max(p.length for p in relative)
    distance = max(5.0, radius*3+scale)
    camera.location = center + direction*distance + right*x_offset + up*y_offset
    camera.data.clip_start = 0.01
    camera.data.clip_end = max(1000.0, distance+radius*10)
