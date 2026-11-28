from dataclasses import replace
import random
from studio.prompt.validator import validate_spec

def variant_spec(spec, index):
    validate_spec(spec)
    if type(index) is not int or not 0 <= index < spec.count:
        raise ValueError("Variant index outside batch")
    seed = spec.seed + index
    updates = {"seed": seed, "count": 1}
    if spec.vary:
        rng = random.Random(seed)
        candidates = {"camera": rng.choice(("front", "side", "top", "isometric")),
                      "lighting": rng.choice(("studio", "neon", "natural", "backlight")),
                      "rotation_deg": max(-360., min(360., spec.rotation_deg + rng.uniform(-12,12))),
                      "object_scale": max(.1, min(4., spec.object_scale * rng.uniform(.9,1.1)))}
        updates.update({k:v for k,v in candidates.items() if k not in spec.locked_fields})
    result = replace(spec, **updates)
    validate_spec(result)
    return result
