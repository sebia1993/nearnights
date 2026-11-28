"""Validated allowlist for the three supported scene families."""
from studio.prompt.validator import validate_spec
from . import technology, abstract, product

GENERATORS = {
    "technology": technology.build,
    "abstract": abstract.build,
    "product": product.build,
}


def generate_scene(spec):
    validate_spec(spec)
    return GENERATORS[spec.template](spec)
