"""Read-only consistency review of a CPU or RTX smoke bundle, not inference attestation."""
import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import uuid

from PIL import Image


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _read(root, relative, limit):
    path = root / relative
    for part in (path, *path.parents):
        if part == root:
            break
        _require(not part.is_symlink() and not getattr(part, 'is_junction', lambda: False)(),
                 'Unsafe evidence path')
    _require(path.resolve(strict=True) == path and path.is_file(), 'Unsafe evidence file')
    with path.open('rb') as stream:
        raw = stream.read(limit + 1)
    _require(len(raw) <= limit, 'Evidence file exceeds limit')
    return raw


def _object(pairs):
    result = {}
    for key, value in pairs:
        _require(key not in result, 'Duplicate JSON key')
        result[key] = value
    return result


def _json(root, relative):
    value = json.loads(_read(root, relative, 256 * 1024), object_pairs_hook=_object)
    _require(isinstance(value, dict), 'Expected evidence object')
    return value



def _review_png(raw, size):
    # Inspect the declared dimensions before invoking a decoder. Require a
    # single complete PNG stream, not an image with trailing hidden bytes.
    _require(raw.startswith(b'\x89PNG\r\n\x1a\n') and raw[8:16] == b'\x00\x00\x00\rIHDR'
             and tuple(int.from_bytes(raw[i:i+4], 'big') for i in (16, 20)) == (size, size),
             'Wrong PNG signature or dimensions')
    pos = 8
    while pos + 12 <= len(raw):
        length = int.from_bytes(raw[pos:pos+4], 'big')
        end = pos + 12 + length
        _require(end <= len(raw), 'Truncated PNG chunk')
        if raw[pos+4:pos+8] == b'IEND':
            _require(length == 0 and end == len(raw), 'Invalid PNG end')
            break
        pos = end
    else:
        raise ValueError('Missing PNG end')
    with Image.open(BytesIO(raw), formats=['PNG']) as image:
        _require(image.format == 'PNG' and image.size == (size, size) and getattr(image, 'n_frames', 1) == 1,
                 'Wrong image format or dimensions')
        image.verify()
    with Image.open(BytesIO(raw), formats=['PNG']) as image:
        image.load()


def _review_smoke(directory, expected_sha, *, rtx, ledger=False):
    kind, profile, size, steps = ('rtx', 'GPU', 1024, 20) if rtx else ('cpu', 'CPU', 512, 1)
    _require(isinstance(expected_sha, str) and re.fullmatch(r'[0-9a-f]{40}', expected_sha), 'Expected full source SHA')
    root = Path(directory).resolve(strict=True)
    _require(root.is_dir(), 'Expected evidence directory')
    try:
        report = _json(root, f'{kind}-smoke.json')
        _require(type(report['schema']) is int and report['schema'] == 2 and report['status'] == f'{kind}_smoke_observation', 'Wrong report kind')
        source = report['source']
        _require(source['source_sha'] == expected_sha and source['checkout_clean'] is True and source['evidence_kind'] == 'local_git_observation', 'Wrong source observation')
        _require(report['gpu_verified'] is False and report['offline_verified'] is False and report['runtime']['profile'] == profile, 'Wrong smoke observation flags')
        if rtx:
            devices = report['runtime']['devices']
            _require(isinstance(devices, list) and any(
                isinstance(d, dict) and d.get('type') == 'cuda'
                and isinstance(d.get('name'), str) and 'nvidia' in d['name'].lower()
                and 'rtx' in d['name'].lower() for d in devices),
                'NVIDIA RTX CUDA runtime observation required')
        job = report['job_id']
        _require(isinstance(job, str) and re.fullmatch(r'[0-9a-f]{32}', job), 'Invalid job identifier')
        prompt = report['prompt_id']
        _require(isinstance(prompt, str) and str(uuid.UUID(prompt)) == prompt, 'Invalid prompt identifier')
        req = report['request']
        _require(all(type(req[k]) is int and req[k] == v for k, v in dict(width=size, height=size, steps=steps, count=1, seed=0).items()) and type(req['cfg']) in (int, float) and req['cfg'] == 7, 'Wrong smoke settings')
        _require(report['model']['model_id'] == req['model_id'], 'Wrong model observation')
        folder = Path('images') / job
        manifest = _json(root, folder / 'manifest.json')
        _require(type(manifest['schema']) is int and manifest['schema'] == 1 and manifest['status'] == 'completed' and manifest['job_id'] == job and manifest['prompt_id'] == prompt and manifest['request'] == req, 'Manifest does not match report')
        _require(manifest['observation'] == dict(schema=1, stage='before_enqueue', runtime=report['runtime'], model=dict(report['model'], status='local_file_matched')), 'Manifest observation mismatch')
        raw = _read(root, folder / 'image.png', 32 * 1024 * 1024)
        digest = sha256(raw).hexdigest()
        _require(report['output'] == dict(sha256=digest, width=size, height=size) and manifest['sha256'] == digest, 'Image digest or dimensions mismatch')
        _review_png(raw, size)
        thumbnail = _read(root, folder / 'thumbnail.png', 2 * 1024 * 1024)
        thumbnail_digest = sha256(thumbnail).hexdigest()
        _require(manifest['thumbnail_sha256'] == thumbnail_digest, 'Thumbnail digest mismatch')
        _review_png(thumbnail, 320)
    except (KeyError, TypeError, OSError, SyntaxError, Image.DecompressionBombError) as exc:
        raise ValueError('Invalid or incomplete smoke bundle') from exc
    result = dict(status='files_consistent_only', source_sha=expected_sha, job_id=job,
                  image_sha256=digest, thumbnail_sha256=thumbnail_digest, actual_inference_verified=False,
                  gpu_verified=False, offline_verified=False, release_verified=False)
    if ledger:
        from .ledger_review import review_smoke_ledger
        result.update(review_smoke_ledger(root, manifest))
    return result


def review_cpu_smoke(directory, expected_sha, *, ledger=False):
    return _review_smoke(directory, expected_sha, rtx=False, ledger=ledger)


def review_rtx_smoke(directory, expected_sha, *, ledger=False):
    return _review_smoke(directory, expected_sha, rtx=True, ledger=ledger)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-dir', type=Path, required=True)
    parser.add_argument('--source-sha', required=True)
    parser.add_argument('--rtx', action='store_true', help='Review an RTX observation instead of CPU.')
    parser.add_argument('--ledger', action='store_true', help='Also cross-check the closed jobs.db snapshot.')
    args = parser.parse_args()
    review = review_rtx_smoke if args.rtx else review_cpu_smoke
    print(json.dumps(review(args.run_dir, args.source_sha, ledger=args.ledger), indent=2))


if __name__ == '__main__':
    main()
