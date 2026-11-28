"""Shared, role-specific materials in Blender scene-linear RGB."""
import re
import bpy

MATERIALS = {
    "metal": (0.9, 0.28, 0.0, 1.45),
    "glass": (0.0, 0.12, 1.0, 1.45),
    "plastic": (0.0, 0.32, 0.0, 1.46),
    "ceramic": (0.0, 0.24, 0.0, 1.5),
    "matte": (0.0, 0.8, 0.0, 1.45),
}


def linear_rgb(color: str) -> tuple:
    if not isinstance(color, str) or not re.fullmatch(r"#[0-9A-Fa-f]{6}", color):
        raise ValueError("Expected #RRGGBB")
    def channel(value):
        s = value / 255.0
        return s / 12.92 if s <= 0.04045 else ((s + 0.055) / 1.055) ** 2.4
    return tuple(channel(int(color[i:i+2], 16)) for i in (1, 3, 5))


def make_material(name: str, color: str, material: str, emission: bool = False) -> bpy.types.Material:
    if material not in MATERIALS:
        raise ValueError("Unsupported material")
    rgb = linear_rgb(color)
    metallic, roughness, transmission, ior = MATERIALS[material]
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    mat.diffuse_color = (*rgb, 1.0)
    nodes = mat.node_tree.nodes
    nodes.clear()
    shader = nodes.new("ShaderNodeBsdfPrincipled")
    shader.inputs["Base Color"].default_value = (*rgb, 1.0)
    shader.inputs["Metallic"].default_value = metallic
    shader.inputs["Roughness"].default_value = roughness
    shader.inputs["IOR"].default_value = ior
    shader.inputs["Transmission Weight"].default_value = transmission
    if emission:
        shader.inputs["Emission Color"].default_value = (*rgb, 1.0)
        shader.inputs["Emission Strength"].default_value = 2.5
    output = nodes.new("ShaderNodeOutputMaterial")
    shader.location = (-220, 0)
    output.location = (100, 0)
    mat.node_tree.links.new(shader.outputs["BSDF"], output.inputs["Surface"])
    return mat
