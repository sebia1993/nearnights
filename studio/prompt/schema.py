"""Serializable, non-executable scene contract. This module never imports bpy."""
from dataclasses import dataclass, asdict, fields
from typing import Optional


@dataclass(frozen=True)
class SceneSpec:
    schema_version: int = 1
    template: str = "technology"
    object_kind: str = "ai_chip"
    object_count: int = 1
    object_scale: float = 1.0
    rotation_deg: float = 0.0
    background_color: str = "#101828"
    background_style: str = "solid"
    object_color: str = "#9CA3AF"
    emission_color: str = "#008CFF"
    material: str = "metal"
    lighting: str = "studio"
    camera: str = "isometric"
    subject_position: str = "center"
    copy_space: str = "none"
    style: str = "neutral"
    width: int = 6000
    height: int = 4000
    percent: int = 25
    samples: int = 32
    count: int = 1
    seed: int = 117
    vary: bool = True
    locked_fields: tuple[str, ...] = ()
    image_format: str = "PNG"
    save_blend: bool = False

    def to_dict(self) -> dict:
        data = asdict(self)
        data["locked_fields"] = list(self.locked_fields)
        return data

    @classmethod
    def from_dict(cls, data: dict) -> "SceneSpec":
        from .validator import validate_spec
        expected = {field.name for field in fields(cls)}
        if type(data) is not dict or set(data) != expected:
            raise ValueError("Invalid or unknown scene fields")
        if type(data["locked_fields"]) is not list:
            raise ValueError("locked_fields must be a JSON array")
        values = dict(data)
        values["locked_fields"] = tuple(values["locked_fields"])
        spec = cls(**values)
        validate_spec(spec)
        return spec


@dataclass(frozen=True)
class AnalysisResult:
    spec: Optional[SceneSpec]
    recognized: list[str]
    defaults: list[str]
    warnings: list[str]
    unsupported: list[str]
    errors: list[str]

    @property
    def ready(self) -> bool:
        return self.spec is not None and not self.unsupported and not self.errors
