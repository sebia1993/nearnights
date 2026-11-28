"""Strict validation for both desktop and external Blender processes."""
import math
import re
from dataclasses import fields
from .schema import SceneSpec

OBJECTS = {
    "technology": {"ai_chip"},
    "abstract": {"sphere", "cube", "cylinder", "ring"},
    "product": {"round_podium", "square_podium"},
}
RATIOS = {"1:1": (4000, 4000), "3:2": (6000, 4000), "2:3": (4000, 6000),
          "16:9": (6000, 3375), "9:16": (3375, 6000)}
ENUMS = {
    "template": set(OBJECTS),
    "background_style": {"solid", "gradient", "studio"},
    "material": {"metal", "glass", "plastic", "ceramic", "matte"},
    "lighting": {"studio", "neon", "natural", "backlight"},
    "camera": {"front", "side", "top", "isometric"},
    "subject_position": {"left", "center", "right"},
    "copy_space": {"none", "left", "right"},
    "style": {"neutral", "minimal", "futuristic", "realistic", "luxury"},
    "image_format": {"PNG", "JPEG"},
}


def validate_spec(spec: SceneSpec) -> None:
    if not isinstance(spec, SceneSpec):
        raise ValueError("Expected SceneSpec")
    if type(spec.schema_version) is not int or spec.schema_version != 1:
        raise ValueError("Unsupported schema version")
    for name, options in ENUMS.items():
        value = getattr(spec, name)
        if type(value) is not str or value not in options:
            raise ValueError(f"Unsupported {name}")
    if type(spec.object_kind) is not str or spec.object_kind not in OBJECTS[spec.template]:
        raise ValueError("Object does not belong to template")
    for name, lo, hi in (("object_count", 1, 24), ("width", 256, 8192),
                         ("height", 256, 8192), ("samples", 1, 4096),
                         ("count", 1, 100), ("seed", 0, 2147483647)):
        value = getattr(spec, name)
        if type(value) is not int or not lo <= value <= hi:
            raise ValueError(f"{name} outside supported range")
    if spec.template == "technology" and spec.object_count != 1:
        raise ValueError("Technology currently supports one processor")
    if spec.width * spec.height > 32_000_000:
        raise ValueError("Resolution exceeds 32 megapixels")
    if spec.seed + spec.count - 1 > 2147483647:
        raise ValueError("Seed sequence exceeds supported range")
    if type(spec.percent) is not int or spec.percent not in (25, 50, 100):
        raise ValueError("Unsupported resolution percentage")
    for name, lo, hi in (("object_scale", 0.1, 4.0), ("rotation_deg", -360.0, 360.0)):
        value = getattr(spec, name)
        if type(value) not in (int, float) or not math.isfinite(value) or not lo <= value <= hi:
            raise ValueError(f"{name} outside supported range")
    for name in ("background_color", "object_color", "emission_color"):
        value = getattr(spec, name)
        if type(value) is not str or not re.fullmatch(r"#[0-9A-F]{6}", value):
            raise ValueError(f"Invalid {name}: expected #RRGGBB")
    for name in ("vary", "save_blend"):
        if type(getattr(spec, name)) is not bool:
            raise ValueError(f"Invalid {name}")
    if spec.copy_space != "none" and spec.subject_position != ({"left":"right", "right":"left"}[spec.copy_space]):
        raise ValueError("Subject position conflicts with copy space")
    lockable = {f.name for f in fields(SceneSpec)} - {"schema_version", "locked_fields"}
    locks = spec.locked_fields
    if (type(locks) is not tuple or any(type(x) is not str or x not in lockable for x in locks)
            or tuple(sorted(set(locks))) != locks):
        raise ValueError("Invalid locked_fields")
