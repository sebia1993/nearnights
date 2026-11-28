"""Bounded, deterministic meshes from a closed primitive registry."""
import math
import bpy


def add_primitive(scene, kind: str, name: str, location: tuple, size: float, material) -> bpy.types.Object:
    if kind not in ("sphere", "cube", "cylinder", "ring"):
        raise ValueError("Unsupported primitive")
    if not isinstance(size, (int, float)) or isinstance(size, bool) or not math.isfinite(size) or size <= 0:
        raise ValueError("Primitive size must be positive and finite")
    if len(location) != 3 or not all(math.isfinite(x) for x in location):
        raise ValueError("Invalid location")
    if scene != bpy.context.scene:
        raise ValueError("Primitive target must be the active Blender scene")
    if kind == "sphere":
        bpy.ops.mesh.primitive_uv_sphere_add(segments=48, ring_count=24, radius=size, location=location)
    elif kind == "cube":
        bpy.ops.mesh.primitive_cube_add(size=2*size, location=location)
    elif kind == "cylinder":
        bpy.ops.mesh.primitive_cylinder_add(vertices=64, radius=size, depth=2*size, location=location)
    else:
        bpy.ops.mesh.primitive_torus_add(major_segments=64, minor_segments=20,
                                        major_radius=0.72*size, minor_radius=0.24*size,
                                        location=location)
    obj = bpy.context.object
    obj.name = name
    if material is not None:
        obj.data.materials.append(material)
    if kind in ("sphere", "ring"):
        for polygon in obj.data.polygons:
            polygon.use_smooth = True
    elif kind == "cylinder":
        for polygon in obj.data.polygons:
            polygon.use_smooth = abs(polygon.normal.z) < 0.5
    return obj
