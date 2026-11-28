"""Entry point executed only inside Blender background mode."""
import json
import math
from pathlib import Path
import random
import runpy
import sys
import bpy
from mathutils import Vector


def configure_device(scene, requested):
    scene.cycles.device = "CPU"
    if requested == "CPU":
        print("RENDER_DEVICE=CPU", flush=True)
        return
    prefs = bpy.context.preferences.addons["cycles"].preferences
    candidates = ("OPTIX", "CUDA", "HIP", "METAL", "ONEAPI") if requested == "AUTO" else (requested,)
    errors = []
    for backend in candidates:
        try:
            prefs.compute_device_type = backend
            prefs.refresh_devices()
            devices = [d for d in prefs.devices if d.type == backend]
            if not devices:
                raise RuntimeError("No compatible device")
            for device in prefs.devices:
                device.use = device.type == backend
            scene.cycles.device = "GPU"
            print("RENDER_DEVICE=" + backend + ": " + ", ".join(d.name for d in devices), flush=True)
            return
        except Exception as exc:
            errors.append(backend + ": " + str(exc))
    if requested != "AUTO":
        raise RuntimeError("Requested GPU unavailable: " + "; ".join(errors))
    print("RENDER_DEVICE=CPU (no compatible GPU detected)", flush=True)


PALETTES = {
    "cyan": ((.018,.48,1), (.008,.16,.6)),
    "violet": ((.56,.12,1), (.20,.035,.55)),
    "amber": ((1,.35,.035), (.55,.13,.008)),
}


def apply_palette(scene, palette):
    colors = PALETTES[palette]
    if palette == "cyan":
        return
    for name, color in zip(("Active cyan data", "Low intensity signal"), colors):
        material = bpy.data.materials.get(name)
        node = material.node_tree.nodes.get("Principled BSDF")
        node.inputs["Base Color"].default_value = (*tuple(c * .25 for c in color), 1)
        emission = node.inputs.get("Emission Color")
        if emission is None:
            emission = node.inputs.get("Emission")
        if emission is not None:
            emission.default_value = (*color, 1)
    # Preserve the original navy PCB and neutral key light; tint rim accents only.
    rim = scene.objects.get("Cold rim strip")
    if rim:
        rim.data.color = colors[0]


def main():
    config_path = Path(sys.argv[sys.argv.index("--") + 1])
    config = json.loads(config_path.read_text(encoding="utf-8"))
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from studio.core import SCRIPT, validate_job
    spec = validate_job(config, config_path)
    if bpy.app.version < (4, 2, 0):
        raise RuntimeError("Blender 4.2 or newer is required")
    if spec is not None:
        from studio.generators.registry import generate_scene
        scene = generate_scene(spec)
        configure_device(scene, config["device"])
        scene.render.filepath = config["image"]
        scene.render.use_file_extension = True
        if spec.save_blend:
            bpy.context.preferences.filepaths.save_version = 0
            bpy.ops.wm.save_as_mainfile(filepath=config["blend"])
        bpy.ops.render.render(write_still=True, scene=scene.name)
        if not Path(config["image"]).is_file():
            raise RuntimeError("Renderer returned without creating image")
        print("RENDER_COMPLETE=" + config["image"], flush=True)
        return
    namespace = runpy.run_path(str(SCRIPT))
    scene = namespace["scene"]
    apply_palette(scene, config["palette"])
    if config["vary_camera"]:
        rng = random.Random(config["seed"])
        angle = rng.uniform(-.16, .16)
        x, y, z = scene.camera.location
        scene.camera.location = (x*math.cos(angle)-y*math.sin(angle),
                                 x*math.sin(angle)+y*math.cos(angle), z)
        scene.camera.rotation_euler = (Vector((0, 0, .05)) -
                                       scene.camera.location).to_track_quat("-Z", "Y").to_euler()
    scene.render.engine = "CYCLES"
    scene.cycles.samples = int(config["samples"])
    scene.cycles.use_denoising = True
    configure_device(scene, config["device"])
    scene.render.resolution_percentage = int(config["percent"])
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.filepath = config["image"]
    scene.render.use_file_extension = True
    bpy.ops.render.render(write_still=True, scene=scene.name)
    if not Path(config["image"]).is_file():
        raise RuntimeError("Renderer returned without creating PNG")
    print("RENDER_COMPLETE=" + config["image"], flush=True)


if __name__ == "__main__":
    main()
