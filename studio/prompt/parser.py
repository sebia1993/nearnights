"""Conservative, deterministic natural-language-to-scene parser."""
import re
import unicodedata
from dataclasses import fields
from .schema import SceneSpec, AnalysisResult
from .validator import RATIOS, validate_spec
from . import vocabulary as v

MAX_PROMPT = 4096
NUMBER = r"[+-]?\d+(?:\.\d+)?"
INTEGER = r"[+-]?\d+"
COLORS = r"(?:#[0-9a-f]{6}(?![0-9a-f])|" + v.aliases(v.COLORS) + ")"
COLOR_ROLES = {
    "background":"background_color", "배경":"background_color",
    "object":"object_color", "사물":"object_color", "피사체":"object_color",
    "emission":"emission_color", "발광":"emission_color", "neon":"emission_color", "네온":"emission_color",
}
FILLER = re.compile(
    r"(?<![a-z0-9])(?:and|with|on|in|a|an|the|please|create|generate|make|render|image|images|design|"
    r"advertising|advertisement|stock image|high quality)(?![a-z0-9])|"
    r"(?:배치하고|배치해줘|배치|만들어줘|만들어 주세요|생성해줘|생성해 주세요|생성|"
    r"광고 문구를 넣을 수 있도록|광고용|스톡 이미지|고품질|디자인|재질의|재질|색상|"
    r"빛나는|발광하는|빛이 나는|사용한|사용하여|설정|해상도|그리고|으로|에서|에는|"
    r"에|을|를|은|는|과|와|의|로|에다가|해줘)(?=\s|[,.;:!?。]|$)"
)
NEGATION = re.compile(r"(?<![a-z0-9])(?:not|without|except|instead of)(?![a-z0-9])|말고|제외|아닌|하지 않")


def parse_prompt(text: str) -> AnalysisResult:
    if type(text) is not str or not text.strip() or len(text) > MAX_PROMPT:
        return AnalysisResult(None, [], [], [], [], ["Prompt must contain 1–4096 characters"])
    remaining = " ".join(unicodedata.normalize("NFKC", text).lower().split())
    if len(remaining) > MAX_PROMPT:
        return AnalysisResult(None, [], [], [], [], ["Normalized prompt is too long"])
    # Explicit negation needs user resolution; never silently invert instructions.
    if NEGATION.search(remaining.replace("no copy space", "")):
        return AnalysisResult(None, [], [], [], [], ["Negation or exclusion requires explicit supported settings"])

    values = {}
    recognized = []
    errors = []
    warnings = []
    ratio = None
    resolution = None
    quality = None

    def set_value(key, value):
        if key in values and values[key] != value:
            errors.append(f"Conflicting {key}: {values[key]} / {value}")
        else:
            values[key] = value
            if key not in recognized:
                recognized.append(key)

    def consume(pattern, action):
        nonlocal remaining
        matches = list(re.finditer(pattern, remaining))
        for m in matches:
            action(m)
        for m in reversed(matches):
            remaining = remaining[:m.start()] + " " * (m.end()-m.start()) + remaining[m.end():]

    def lookup(mapping, match):
        return mapping[" ".join(match.group(0).split())]

    def mapped(mapping, key):
        consume(v.aliases(mapping), lambda m: set_value(key, lookup(mapping, m)))

    def object_match(m):
        template, kind = lookup(v.OBJECTS, m)
        set_value("template", template)
        set_value("object_kind", kind)

    # Long phrases before constituent words, so a podium is not mistaken for a cylinder.
    consume(v.aliases(v.OBJECTS), object_match)

    def ratio_match(m):
        nonlocal ratio
        val = m.group(1) + ":" + m.group(2)
        if val not in RATIOS:
            errors.append(f"Unsupported aspect ratio: {val}")
        elif ratio is not None and ratio != val:
            errors.append("Conflicting aspect ratios")
        else:
            ratio = val

    def resolution_match(m):
        nonlocal resolution
        try:
            val = (int(m.group(1)), int(m.group(2)))
        except ValueError:
            errors.append("Invalid resolution")
            return
        if resolution is not None and resolution != val:
            errors.append("Conflicting resolutions")
        else:
            resolution = val

    consume(r"(?<!\d)(" + INTEGER + r")\s*[x×]\s*(" + INTEGER + r")(?!\d)", resolution_match)
    consume(r"(?<!\d)(\d{1,2})\s*:\s*(\d{1,2})(?!\d)", ratio_match)
    if resolution is not None and ratio is not None:
        rw, rh = RATIOS[ratio]
        if resolution[0] * rh != resolution[1] * rw:
            errors.append("Explicit resolution conflicts with aspect ratio")
    if resolution is not None or ratio is not None:
        w, h = resolution if resolution is not None else RATIOS[ratio]
        set_value("width", w)
        set_value("height", h)

    def numeric(pattern, key, converter):
        def handler(m):
            try:
                set_value(key, converter(m.group(1)))
            except (ValueError, OverflowError):
                errors.append(f"Invalid {key}")
        consume(pattern, handler)

    numeric(r"(?<![\d.])(" + INTEGER + r")\s*(?:장|images?(?![a-z0-9]))", "count", int)
    numeric(r"(?<![\d.])(" + INTEGER + r")\s*(?:개|objects?(?![a-z0-9]))", "object_count", int)
    numeric(r"(?:\bsize\b|크기)\s*(" + NUMBER + r")", "object_scale", float)
    numeric(r"(?:\brotation\b|회전)\s*(" + NUMBER + r")\s*(?:degrees?\b|도|°)?", "rotation_deg", float)
    numeric(r"(?:\bseed\b|시드)\s*(" + INTEGER + r")", "seed", int)
    numeric(r"(?:\bsamples?\b|샘플)\s*(" + INTEGER + r")", "samples", int)

    def quality_match(m):
        nonlocal quality
        value = lookup(v.QUALITY, m)
        if quality is not None and quality != value:
            errors.append("Conflicting quality levels")
        else:
            quality = value

    consume(v.aliases(v.QUALITY), quality_match)
    def percent_match(m):
        nonlocal quality
        value = int(m.group(1))
        if quality is not None and quality != value:
            errors.append("Conflicting quality levels")
        else:
            quality = value
    consume(r"(?<!\d)(25|50|100)\s*%", percent_match)
    if quality is not None:
        set_value("percent", quality)
        if "samples" not in values:
            set_value("samples", {25:32, 50:64, 100:96}[quality])

    def color_value(token):
        return token.upper() if token.startswith("#") else v.COLORS[" ".join(token.split())]

    role_pattern = v.aliases(COLOR_ROLES)
    def role_color(color, role):
        role = " ".join(role.split())
        set_value(COLOR_ROLES[role], color_value(color))
        if role in ("neon", "네온"):
            set_value("lighting", "neon")

    consume("(" + COLORS + r")\s*(" + role_pattern + ")", lambda m: role_color(m.group(1), m.group(2)))
    consume("(" + role_pattern + r")\s*(?:색상\s*|색\s*|은\s*|는\s*|:\s*)?(" + COLORS + ")",
            lambda m: role_color(m.group(2), m.group(1)))
    mapped(v.COPY, "copy_space")
    # Natural copy-space phrase including Korean particles and advertisement intent.
    consume(r"(오른쪽|우측|왼쪽|좌측)(?:에는|에)?\s*(?:광고용\s*|광고 문구를 넣을 수 있도록\s*)?여백(?:을)?",
            lambda m: set_value("copy_space", "right" if m.group(1) in ("오른쪽","우측") else "left"))
    mapped(v.POSITION, "subject_position")
    if values.get("copy_space") in ("left", "right") and "subject_position" not in values:
        set_value("subject_position", "right" if values["copy_space"] == "left" else "left")
    mapped(v.BACKGROUND, "background_style")
    mapped(v.MATERIALS, "material")
    mapped(v.LIGHTING, "lighting")
    mapped(v.CAMERA, "camera")
    mapped(v.STYLE, "style")
    mapped(v.SAVE_BLEND, "save_blend")
    mapped(v.FORMATS, "image_format")
    mapped(v.VARIATIONS, "vary")
    consume(COLORS, lambda m: set_value("object_color", color_value(m.group(0))))

    # Only known grammatical filler and punctuation can remain.
    for _ in range(3):
        remaining = FILLER.sub(" ", remaining)
    residual = " ".join(re.sub(r"[,.;:!?。()\[\]\s]+", " ", remaining).split())
    unsupported = [residual] if residual else []
    if "template" not in values:
        errors.append("No supported object or template specified")
        return AnalysisResult(None, sorted(recognized), [], warnings, unsupported, errors)

    explicit = set(values)
    if values["template"] == "abstract":
        values.setdefault("material", "matte")
    elif values["template"] == "product":
        values.setdefault("material", "ceramic")
        values.setdefault("background_style", "studio")
    if quality is not None and "samples" in values:
        explicit.add("samples")
    values["locked_fields"] = tuple(sorted(explicit))
    try:
        spec = SceneSpec(**values)
        validate_spec(spec)
    except (TypeError, ValueError) as exc:
        errors.append(str(exc))
        spec = None
    defaults = sorted(f.name for f in fields(SceneSpec)
                      if f.name not in explicit and f.name not in ("schema_version", "locked_fields"))
    return AnalysisResult(spec, sorted(recognized), defaults, warnings, unsupported, errors)
