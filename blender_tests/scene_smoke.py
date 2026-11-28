"""Headless Blender integration checks, run inside Blender (not desktop Python)."""
from dataclasses import replace
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

from studio.prompt.schema import SceneSpec
from studio.prompt.validator import RATIOS
from studio.scene.materials import make_material
from studio.scene.primitives import add_primitive
from studio.scene.lighting import apply_lighting
from studio.scene.composition import apply_background
from studio.scene.camera import apply_camera


def reset_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    return bpy.context.scene


def principled(material):
    return next(node for node in material.node_tree.nodes if node.type == "BSDF_PRINCIPLED")


def corners(obj):
    bpy.context.view_layer.update()
    return tuple(obj.matrix_world @ Vector(corner) for corner in obj.bound_box)


def lights(scene):
    return [obj for obj in scene.objects if obj.type == "LIGHT"]


class ComponentChecks(unittest.TestCase):
    def setUp(self):
        self.scene = reset_scene()

    def test_metal_color_is_linearized(self):
        mat = make_material("Metal fixture", "#8080FF", "metal")
        self.assertTrue(mat.use_nodes)
        node = principled(mat)
        rgba = node.inputs["Base Color"].default_value
        self.assertAlmostEqual(rgba[0], 0.21586, places=4)
        self.assertAlmostEqual(rgba[1], 0.21586, places=4)
        self.assertAlmostEqual(rgba[2], 1.0, places=4)
        self.assertGreaterEqual(node.inputs["Metallic"].default_value, 0.8)
        self.assertGreater(node.inputs["Roughness"].default_value, 0.0)
        self.assertLess(node.inputs["Roughness"].default_value, 0.5)

    def test_glass_matte_and_emission(self):
        glass = principled(make_material("Glass fixture", "#FFFFFF", "glass"))
        self.assertGreaterEqual(glass.inputs["Transmission Weight"].default_value, 0.9)
        matte = principled(make_material("Matte fixture", "#008CFF", "matte"))
        self.assertAlmostEqual(matte.inputs["Metallic"].default_value, 0.0)
        self.assertGreaterEqual(matte.inputs["Roughness"].default_value, 0.6)
        neon = principled(make_material("Neon fixture", "#008CFF", "plastic", emission=True))
        rgba = neon.inputs["Emission Color"].default_value
        self.assertAlmostEqual(rgba[0], 0.0)
        self.assertAlmostEqual(rgba[1], 0.26225, places=4)
        self.assertAlmostEqual(rgba[2], 1.0)
        self.assertGreater(neon.inputs["Emission Strength"].default_value, 0.0)

    def test_primitive_meshes_are_placed_and_linked(self):
        material = make_material("Shared", "#AABBCC", "ceramic")
        for i, kind in enumerate(("sphere", "cube", "cylinder", "ring")):
            with self.subTest(kind=kind):
                location = (float(i * 3), 1.0, 2.0)
                obj = add_primitive(self.scene, kind, kind, location, 1.0, material)
                self.assertEqual(obj.type, "MESH")
                self.assertIn(obj.name, self.scene.objects)
                self.assertEqual(tuple(obj.location), location)
                self.assertGreater(len(obj.data.vertices), 0)
                self.assertIs(obj.data.materials[0], material)
                for size in obj.dimensions:
                    self.assertGreater(size, 0)
                    self.assertLessEqual(size, 2.001)
        ring = self.scene.objects["ring"]
        self.assertTrue(all(v.co.xy.length > 0.05 for v in ring.data.vertices))

    def test_unsupported_primitive_is_rejected(self):
        with self.assertRaises(ValueError):
            add_primitive(self.scene, "unknown", "invalid", (0,0,0), 1.0, None)
        self.assertEqual(len(self.scene.objects), 0)

    def test_camera_framing_across_ratios(self):
        obj = add_primitive(self.scene, "cube", "subject", (2.0,-1.0,1.0), 1.0,
                            make_material("Subject", "#AAEEFF", "matte"))
        bounds = corners(obj)
        # World-space corners are the camera API contract, not object-local coordinates.
        for ratio, (width, height) in RATIOS.items():
            for view in ("front", "side", "top", "isometric"):
                for copy, position in (("right","left"), ("left","right"), ("none","center")):
                    with self.subTest(ratio=ratio, view=view, copy=copy):
                        spec = replace(SceneSpec(), width=width, height=height, percent=100,
                                       camera=view, subject_position=position, copy_space=copy)
                        apply_camera(self.scene, spec, bounds)
                        self.assertIsNotNone(self.scene.camera)
                        self.assertEqual((self.scene.render.resolution_x,self.scene.render.resolution_y),(width,height))
                        bpy.context.view_layer.update()
                        projected = [world_to_camera_view(self.scene,self.scene.camera,point) for point in bounds]
                        self.assertTrue(all(p.z > 0 for p in projected))
                        xs, ys = [p.x for p in projected], [p.y for p in projected]
                        self.assertGreaterEqual(min(xs), 0.03)
                        self.assertLessEqual(max(xs), 0.97)
                        self.assertGreaterEqual(min(ys), 0.03)
                        self.assertLessEqual(max(ys), 0.97)
                        if copy == "right":
                            self.assertLessEqual(max(xs), 0.49)
                        elif copy == "left":
                            self.assertGreaterEqual(min(xs), 0.51)
                        else:
                            self.assertAlmostEqual((min(xs)+max(xs))/2, 0.5, delta=0.06)
        self.assertEqual(sum(obj.type == "CAMERA" for obj in self.scene.objects),1)

    def test_background_color_and_styles(self):
        spec = replace(SceneSpec(), background_color="#808080")
        apply_background(self.scene, spec)
        self.assertIsNotNone(self.scene.world)
        self.assertTrue(self.scene.world.use_nodes)
        bg = next(n for n in self.scene.world.node_tree.nodes if n.type == "BACKGROUND")
        self.assertAlmostEqual(bg.inputs["Color"].default_value[0],0.21586,places=4)
        apply_background(self.scene, replace(spec,background_style="gradient"))
        self.assertTrue(any(n.type=="VALTORGB" for n in self.scene.world.node_tree.nodes))
        apply_background(self.scene, replace(spec,background_style="studio"))
        self.assertTrue(any(o.type=="MESH" for o in self.scene.objects))

    def test_lighting_presets_are_distinct_and_repeatable(self):
        signatures = {}
        for preset in ("studio","neon","natural","backlight"):
            spec = replace(SceneSpec(), lighting=preset, emission_color="#FF0080")
            apply_lighting(self.scene,spec)
            current = lights(self.scene)
            self.assertGreaterEqual(len(current),1)
            self.assertTrue(all(o.data.energy > 0 for o in current))
            signature = sorted((o.data.type, tuple(round(x,4) for x in o.location),
                                round(o.data.energy,4),tuple(round(x,4) for x in o.data.color))
                               for o in current)
            signatures[preset] = signature
            apply_lighting(self.scene,spec)
            self.assertEqual(signature,sorted((o.data.type,tuple(round(x,4) for x in o.location),
                                               round(o.data.energy,4),tuple(round(x,4) for x in o.data.color))
                                              for o in lights(self.scene)))
        self.assertEqual(len({repr(x) for x in signatures.values()}),4)



class GeneratorChecks(unittest.TestCase):
    def setUp(self):
        reset_scene()

    def generate(self, spec):
        from studio.generators.registry import generate_scene
        scene = generate_scene(spec)
        self.assertIs(scene,bpy.context.scene)
        self.assertEqual((scene.render.resolution_x,scene.render.resolution_y,
                          scene.render.resolution_percentage),(spec.width,spec.height,spec.percent))
        self.assertIsNotNone(scene.camera)
        return scene

    def assert_color(self,obj,expected,socket="Base Color"):
        shader = principled(obj.data.materials[0])
        for actual,want in zip(shader.inputs[socket].default_value[:3],expected):
            self.assertAlmostEqual(actual,want,places=4)

    def assert_copy_space(self,scene,objects):
        points = [world_to_camera_view(scene,scene.camera,p) for obj in objects for p in corners(obj)]
        self.assertTrue(points)
        self.assertTrue(all(0.03 <= p.x <= 0.49 and 0.03 <= p.y <= 0.97 and p.z > 0 for p in points))

    def assert_render(self,scene):
        from array import array
        from tempfile import TemporaryDirectory
        scene.render.engine = "CYCLES"
        scene.cycles.device = "CPU"
        scene.cycles.samples = 4
        scene.cycles.use_denoising = True
        scene.render.image_settings.file_format = "PNG"
        scene.render.image_settings.color_mode = "RGB"
        scene.render.use_file_extension = True
        with TemporaryDirectory() as folder:
            path = Path(folder) / "fixture.png"
            scene.render.filepath = str(path)
            bpy.ops.render.render(write_still=True,scene=scene.name)
            self.assertTrue(path.is_file())
            self.assertGreater(path.stat().st_size,100)
            image = bpy.data.images.load(str(path),check_existing=False)
            try:
                self.assertEqual(tuple(image.size),(256,192))
                pixels = array("f",[0.0])*len(image.pixels)
                image.pixels.foreach_get(pixels)
                values = [sum(pixels[i:i+3])/3 for i in range(0,len(pixels),4)]
                self.assertGreater(max(values)-min(values),0.03)
            finally:
                bpy.data.images.remove(image)

    def test_technology_preserves_v3_roles_and_render(self):
        spec = replace(SceneSpec(),width=1024,height=768,percent=25,samples=4,
                       object_color="#FF0000",background_color="#000000",emission_color="#008CFF",
                       material="metal",lighting="neon",camera="top",
                       subject_position="left",copy_space="right")
        scene = self.generate(spec)
        for name in ("PCB base","Processor interposer","Copper signal routes"):
            self.assertIn(name,scene.objects)
        self.assert_color(scene.objects["Metal heat spreader"],(1.0,0.0,0.0))
        self.assert_color(scene.objects["Cyan active route segments"],(0.0,0.26225,1.0),"Emission Color")
        self.assertGreaterEqual(principled(scene.objects["Metal heat spreader"].data.materials[0])
                                .inputs["Metallic"].default_value,0.8)
        self.assert_copy_space(scene,[scene.objects["Processor interposer"]])
        self.assert_render(scene)

    def test_abstract_spheres_material_and_render(self):
        spec = replace(SceneSpec(),template="abstract",object_kind="sphere",object_count=3,
                       object_color="#8000FF",material="matte",width=1024,height=768,
                       percent=25,samples=4,background_style="studio",
                       subject_position="left",copy_space="right")
        scene = self.generate(spec)
        objects = [o for o in scene.objects if o.get("nn_subject")]
        self.assertEqual(len(objects),3)
        for obj in objects:
            self.assertEqual(obj.type,"MESH")
            self.assertGreater(len(obj.data.vertices),100)
            self.assert_color(obj,(0.21586,0.0,1.0))
            self.assertGreaterEqual(principled(obj.data.materials[0]).inputs["Roughness"].default_value,0.6)
        self.assert_copy_space(scene,objects)
        self.assertTrue(any(o.get("nn_studio_floor") for o in scene.objects))
        self.assert_render(scene)

    def test_product_podium_and_render(self):
        spec = replace(SceneSpec(),template="product",object_kind="round_podium",object_color="#FFFFFF",
                       material="ceramic",background_style="studio",width=1024,height=768,percent=25,samples=4)
        scene = self.generate(spec)
        subjects = [o for o in scene.objects if o.get("nn_subject")]
        self.assertEqual(len(subjects),1)
        obj = subjects[0]
        self.assertGreaterEqual(len(obj.data.vertices),64)
        self.assertAlmostEqual(obj.dimensions.x,obj.dimensions.y,places=3)
        self.assertLess(obj.dimensions.z,obj.dimensions.x)
        self.assert_color(obj,(1.0,1.0,1.0))
        self.assertTrue(any(o.get("nn_studio_floor") for o in scene.objects))
        self.assertTrue(lights(scene))
        self.assert_render(scene)

    def test_invalid_registry_input_is_rejected_before_mutation(self):
        from studio.generators.registry import generate_scene
        before = tuple(s.name for s in bpy.data.scenes)
        with self.assertRaises(ValueError):
            generate_scene(replace(SceneSpec(),template="unknown"))
        with self.assertRaises(ValueError):
            generate_scene(replace(SceneSpec(),object_kind="sphere"))
        self.assertEqual(tuple(s.name for s in bpy.data.scenes),before)

    def test_abstract_seed_reproducibility_and_rotation(self):
        spec = replace(SceneSpec(),template="abstract",object_kind="cube",object_count=4,
                       object_scale=1.5,rotation_deg=30.0,seed=42)
        def signature():
            scene = self.generate(spec)
            bpy.context.view_layer.update()
            return sorted((tuple(round(x,5) for x in o.location),
                           tuple(round(x,5) for x in o.rotation_euler),
                           tuple(round(x,5) for x in o.dimensions))
                          for o in scene.objects if o.get("nn_subject"))
        first = signature()
        self.assertEqual(len(first),4)
        self.assertTrue(all(abs(x[1][2]-0.52360)<0.001 for x in first))
        reset_scene()
        self.assertEqual(first,signature())


if __name__ == "__main__":
    args = sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else []
    suites = {"components": ComponentChecks, "generators": GeneratorChecks}
    if len(args) != 1 or args[0] not in suites:
        raise ValueError("Expected -- components or -- generators")
    result = unittest.TextTestRunner(verbosity=2).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(suites[args[0]]))
    if not result.wasSuccessful():
        raise RuntimeError("Blender scene checks failed")
