"""Executed inside Blender on a saved project, with fixed test assertions."""
import sys
import bpy

width, height, percent, fmt = sys.argv[sys.argv.index("--")+1:]
scene = bpy.context.scene
assert scene.camera is not None
assert (scene.render.resolution_x,scene.render.resolution_y,scene.render.resolution_percentage) == (int(width),int(height),int(percent))
assert scene.render.image_settings.file_format == fmt
assert len(scene.objects) > 0
print("REOPEN_OK", flush=True)
