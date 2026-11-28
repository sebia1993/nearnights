"""Controlled world backgrounds and optional studio floor."""
import bpy
from mathutils import Vector
from .materials import linear_rgb, make_material

FLOOR_MARKER = "nn_studio_floor"


def apply_background(scene, spec) -> None:
    if spec.background_style not in ("solid", "gradient", "studio"):
        raise ValueError("Unsupported background")
    color = linear_rgb(spec.background_color)
    for obj in list(scene.objects):
        if obj.get(FLOOR_MARKER):
            bpy.data.objects.remove(obj, do_unlink=True)
    if scene.world is None:
        scene.world = bpy.data.worlds.new("NN World")
    scene.world.use_nodes = True
    nodes, links = scene.world.node_tree.nodes, scene.world.node_tree.links
    nodes.clear()
    bg = nodes.new("ShaderNodeBackground")
    bg.inputs["Color"].default_value = (*color, 1.0)
    bg.inputs["Strength"].default_value = 0.65
    output = nodes.new("ShaderNodeOutputWorld")
    links.new(bg.outputs["Background"], output.inputs["Surface"])
    if spec.background_style == "gradient":
        tex = nodes.new("ShaderNodeTexCoord")
        sep = nodes.new("ShaderNodeSeparateXYZ")
        ramp = nodes.new("ShaderNodeValToRGB")
        links.new(tex.outputs["Normal"], sep.inputs["Vector"])
        links.new(sep.outputs["Z"], ramp.inputs["Fac"])
        ramp.color_ramp.elements[0].position = 0.0
        ramp.color_ramp.elements[0].color = (*(c*0.25 for c in color), 1.0)
        ramp.color_ramp.elements[1].position = 1.0
        ramp.color_ramp.elements[1].color = (*color, 1.0)
        links.new(ramp.outputs["Color"], bg.inputs["Color"])
    if spec.background_style == "studio":
        bpy.context.view_layer.update()
        points = [o.matrix_world @ Vector(p) for o in scene.objects
                  if o.type == "MESH" for p in o.bound_box]
        z = min((p.z for p in points), default=0.0)-0.02
        extent = max((max(abs(p.x),abs(p.y)) for p in points), default=1.0)
        size = max(100.0, extent*20.0)
        mesh = bpy.data.meshes.new("NN Studio Floor")
        mesh.from_pydata([(-size,-size,0),(size,-size,0),(size,size,0),(-size,size,0)], [],
                         [(0,1,2,3)])
        mesh.update()
        floor = bpy.data.objects.new("NN Studio Floor", mesh)
        scene.collection.objects.link(floor)
        floor.location.z = z
        floor[FLOOR_MARKER] = True
        mesh.materials.append(make_material("NN Background", spec.background_color, "matte"))
