"""Review an isolated four-image QA batch without modifying its ledger or images."""
import argparse
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import sqlite3
from tempfile import TemporaryDirectory
import uuid


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _same(left, right):
    return json.dumps(left, sort_keys=True, allow_nan=False) == json.dumps(right, sort_keys=True, allow_nan=False)


def _hex(value, size):
    return isinstance(value, str) and re.fullmatch(r'[0-9a-f]{%d}' % size, value) is not None


def check_batch_records(rows, observations, manifests, *, first_seed):
    """Check record consistency; actual serial scheduling needs separate evidence."""
    _require(type(first_seed) is int and 0 <= first_seed <= 2**64-4, 'Invalid starting seed')
    _require(len(rows) == len(observations) == len(manifests) == 4, 'Expected isolated four-job batch')
    batch = rows[0]['batch_id']
    _require(_hex(batch, 32), 'Invalid batch identity')
    jobs, prompts, clients, result = set(), set(), set(), []
    first_request = first_observation = None
    for index, row in enumerate(rows):
        job, prompt, client = row['id'], row['prompt_id'], row['client_id']
        _require(_hex(job, 32) and job not in jobs and row['batch_id'] == batch, 'Invalid job identity')
        _require(all(isinstance(v, str) and str(uuid.UUID(v)) == v for v in (prompt, client))
                 and prompt not in prompts and client not in clients, 'Invalid engine identity')
        jobs.add(job)
        prompts.add(prompt)
        clients.add(client)
        _require(type(row['ordinal']) is int and row['ordinal'] == index+1 and row['status'] == 'completed'
                 and type(row['cancel_requested']) is int and row['cancel_requested'] == 0
                 and row['retry_of'] is None and row['error'] is None, 'Expected completed original jobs in order')
        req = row['request']
        fixed = dict(width=1024, height=1024, steps=20, count=1, seed=first_seed+index)
        _require(all(type(req[k]) is int and req[k] == v for k, v in fixed.items())
                 and type(req['cfg']) in (int, float) and req['cfg'] == 7, 'Wrong QA generation settings')
        common = {k: v for k, v in req.items() if k != 'seed'}
        obs = observations[job]
        _require(type(obs['schema']) is int and obs['schema'] == 1 and obs['stage'] == 'before_batch_enqueue'
                 and obs['model']['status'] == 'local_file_matched', 'Expected verified batch observation')
        if index == 0:
            first_request, first_observation = common, obs
        _require(_same(common, first_request) and _same(obs, first_observation), 'Batch settings or observation differ')
        out = row['output_path']
        _require(isinstance(out, str) and any(p.is_absolute() and '..' not in p.parts
                 and p.parts[-2:] == (job, 'image.png') for p in (PureWindowsPath(out), PurePosixPath(out))),
                 'Wrong recorded output identity')
        manifest = manifests[job]
        expected = dict(schema=1, status='completed', job_id=job, batch_id=batch, prompt_id=prompt,
                        request=req, created_at=row['created_at'], observation=obs, sampler='euler', scheduler='normal')
        _require(_same({k: manifest[k] for k in expected}, expected), 'Manifest record mismatch')
        _require(all(_hex(manifest[k], 64) for k in ('sha256', 'thumbnail_sha256')), 'Invalid image digest')
        result.append(dict(job_id=job, seed=req['seed'], image_sha256=manifest['sha256'],
                           thumbnail_sha256=manifest['thumbnail_sha256']))
    return dict(status='batch_records_consistent_only', batch_id=batch, jobs=result,
                actual_inference_verified=False, serial_execution_verified=False,
                gpu_verified=False, offline_verified=False, release_verified=False)


def review_batch(ledger_dir, output_root, *, first_seed):
    from .ledger_review import _snapshot, _json_object
    from .smoke_review import _json, _read, _review_png
    from .observations import canonical_observation
    from .workflow import GenerationRequest, validate_request
    try:
        ledger_dir, output_root = (Path(p).resolve(strict=True) for p in (ledger_dir, output_root))
        raw = _snapshot(ledger_dir)
        with TemporaryDirectory(prefix='nearnights-batch-review-') as temp:
            db = Path(temp) / 'jobs.db'
            db.write_bytes(raw)
            with closing(sqlite3.connect(db.as_uri()+'?mode=ro&immutable=1', uri=True)) as conn:
                conn.row_factory = sqlite3.Row
                conn.execute('PRAGMA trusted_schema=OFF')
                conn.execute('PRAGMA query_only=ON')
                budget = 2000
                def progress():
                    nonlocal budget
                    budget -= 1
                    return int(budget <= 0)
                conn.set_progress_handler(progress, 1000)
                _require(conn.execute('PRAGMA user_version').fetchone()[0] == 1, 'Wrong ledger schema')
                tables = conn.execute("SELECT type,sql FROM sqlite_master WHERE name IN ('jobs','job_observations')").fetchall()
                _require(len(tables) == 2 and all(t[0] == 'table' and isinstance(t[1], str)
                         and t[1].upper().startswith('CREATE TABLE ') for t in tables), 'Missing ordinary ledger tables')
                _require([tuple(r) for r in conn.execute('PRAGMA quick_check(1)')] == [('ok',)], 'Ledger integrity check failed')
                rows = [dict(r) for r in conn.execute('SELECT id,batch_id,client_id,prompt_id,request_json,ordinal,status,cancel_requested,retry_of,output_path,error,created_at FROM jobs ORDER BY seq LIMIT 5')]
                obs_rows = conn.execute('SELECT job_id,observation_json FROM job_observations LIMIT 5').fetchall()
        _require(len(rows) == len(obs_rows) == 4, 'Expected isolated four-job ledger')
        observations = {r[0]: _json_object(r[1]) for r in obs_rows}
        manifests = {}
        for row in rows:
            job = row['id']
            _require(_hex(job, 32), 'Invalid job folder identifier')
            row['request'] = _json_object(row.pop('request_json'))
            req = validate_request(GenerationRequest(**row['request']))
            canonical_observation(observations[job], req.model_id)
            manifests[job] = _json(output_root, Path(job)/'manifest.json')
        result = check_batch_records(rows, observations, manifests, first_seed=first_seed)
        for item in result['jobs']:
            folder = Path(item['job_id'])
            for name, size, limit, key in (('image.png', 1024, 32*1024*1024, 'image_sha256'),
                                           ('thumbnail.png', 320, 2*1024*1024, 'thumbnail_sha256')):
                image = _read(output_root, folder/name, limit)
                _require(sha256(image).hexdigest() == item[key], 'Image digest mismatch')
                _review_png(image, size)
        _require(_snapshot(ledger_dir) == raw, 'Ledger changed during review')
        result['status'] = 'batch_files_consistent_only'
        return result
    except (OSError, sqlite3.Error, KeyError, TypeError, SyntaxError) as exc:
        raise ValueError('Invalid or incomplete isolated batch evidence') from exc


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ledger-dir', type=Path, required=True)
    parser.add_argument('--output-root', type=Path, required=True)
    parser.add_argument('--first-seed', type=int, required=True)
    args = parser.parse_args()
    print(json.dumps(review_batch(args.ledger_dir, args.output_root, first_seed=args.first_seed), indent=2))


if __name__ == '__main__':
    main()
