"""Validated request schema and the program-owned SDXL node template."""
from dataclasses import dataclass
import json
import math
from pathlib import Path
import re
import uuid

from .models import checkpoint_name

MAX_SEED = 2**64 - 1
TEMPLATE = Path(__file__).parent / 'workflows' / 'sdxl-text-to-image.json'


@dataclass(frozen=True)
class GenerationRequest:
    prompt_original: str
    prompt_effective: str
    negative: str
    model_id: str
    width: int = 1024
    height: int = 1024
    steps: int = 20
    cfg: float = 7.0
    seed: int = 0
    count: int = 1


def job_hex(value: str) -> str:
    if not isinstance(value, str):
        raise ValueError('Invalid job identifier')
    try:
        return uuid.UUID(value).hex
    except (ValueError, AttributeError) as exc:
        raise ValueError('Invalid job identifier') from exc


def validate_request(request: GenerationRequest) -> GenerationRequest:
    if not isinstance(request, GenerationRequest):
        raise ValueError('Invalid generation request')
    for text, required in ((request.prompt_original, True), (request.prompt_effective, True), (request.negative, False)):
        if not isinstance(text, str) or len(text) > 16000 or '\x00' in text or (required and not text.strip()):
            raise ValueError('Invalid prompt text')
        try:
            text.encode('utf-8')
        except UnicodeError as exc:
            raise ValueError('Invalid prompt encoding') from exc
    checkpoint_name(request.model_id)
    for value in (request.width, request.height):
        if type(value) is not int or not 512 <= value <= 1536 or value % 64:
            raise ValueError('Resolution must be 512–1536 and a multiple of 64')
    if request.width * request.height > 2359296:
        raise ValueError('Pixel count exceeds limit')
    if type(request.steps) is not int or not 1 <= request.steps <= 50:
        raise ValueError('Invalid steps')
    if type(request.cfg) not in (int, float) or not math.isfinite(request.cfg) or not 1 <= request.cfg <= 15:
        raise ValueError('Invalid CFG')
    if type(request.count) is not int or not 1 <= request.count <= 100:
        raise ValueError('Invalid image count')
    if type(request.seed) is not int or not 0 <= request.seed <= MAX_SEED - request.count + 1:
        raise ValueError('Invalid seed or seed range overflow')
    return request


def build_workflow(request: GenerationRequest, job_id: str, seed: int) -> dict:
    request = validate_request(request)
    job = job_hex(job_id)
    if type(seed) is not int or not 0 <= seed <= MAX_SEED:
        raise ValueError('Invalid image seed')
    workflow = json.loads(TEMPLATE.read_text(encoding='utf-8'))
    workflow['1']['inputs']['ckpt_name'] = request.model_id
    workflow['2']['inputs']['text'] = request.prompt_effective
    workflow['3']['inputs']['text'] = request.negative
    workflow['4']['inputs'].update(width=request.width, height=request.height)
    workflow['5']['inputs'].update(seed=seed, steps=request.steps, cfg=request.cfg)
    workflow['7']['inputs']['filename_prefix'] = f'nearnights/{job}/image'
    return workflow


def validate_workflow(workflow: dict) -> str:
    """Reject any topology, links, extra inputs or nodes outside the trusted template."""
    try:
        if not isinstance(workflow, dict):
            raise ValueError('Invalid workflow')
        prefix = workflow['7']['inputs']['filename_prefix']
        match = re.fullmatch(r'nearnights/([0-9a-f]{32})/image', prefix)
        if match is None:
            raise ValueError('Invalid output prefix')
        positive = workflow['2']['inputs']['text']
        latent, sampler = workflow['4']['inputs'], workflow['5']['inputs']
        model = workflow['1']['inputs']['ckpt_name']
        request = GenerationRequest(positive, positive, workflow['3']['inputs']['text'], model,
                                    latent['width'], latent['height'], sampler['steps'], sampler['cfg'], sampler['seed'], 1)
        expected = build_workflow(request, match.group(1), sampler['seed'])
        if json.dumps(workflow, sort_keys=True, allow_nan=False) != json.dumps(expected, sort_keys=True, allow_nan=False):
            raise ValueError('Unapproved workflow changes')
        return model
    except (KeyError, TypeError, IndexError, ValueError, OverflowError) as exc:
        raise ValueError('Invalid or unapproved SDXL workflow') from exc
