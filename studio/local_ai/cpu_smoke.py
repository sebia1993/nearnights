"""Explicit, isolated CPU smoke observation; never a GPU or release gate."""
from dataclasses import asdict, replace
from datetime import datetime, timezone
import math
import time


def _idle(client):
    queue = client.queue()
    return not queue['queue_running'] and not queue['queue_pending']


def _exercise_smoke(runtime, controller, request, *, observe, verify, read,
                    check, consent, timeout=3600, profile):
    """Run one fixed request using an empty ledger and an owned engine.

    The caller holds the worker lease and configuration binding. Observations
    alone cannot establish installation integrity or network isolation.
    Uncertain work is retained, never resubmitted or forcibly interrupted.
    """
    if consent is not True or runtime.config.managed is not True or runtime.config.profile != profile:
        raise ValueError(f'Explicit license consent and a managed {profile} runtime are required')
    size, steps = (512, 1) if profile == 'CPU' else (1024, 20)
    if (request.width, request.height, request.steps, request.count, request.seed, request.cfg) != (size, size, steps, 1, 0, 7.0):
        raise ValueError(f'Expected fixed {profile} smoke parameters')
    if type(timeout) not in (int, float) or not math.isfinite(timeout) or not 0 < timeout <= 86400:
        raise ValueError('Invalid smoke timeout')
    if controller.store.list_jobs() or runtime.owns_process():
        raise ValueError('Use a fresh ledger and a new managed engine')
    check()
    start = time.monotonic()
    runtime.start()
    try:
        if not runtime.owns_process() or not _idle(controller.client):
            raise ValueError('Smoke requires an owned idle engine')
        check()
        observed = observe()
        if observed.get('profile') != profile:
            raise ValueError(f'{profile} runtime observation required')
        if profile == 'GPU' and not any(d.get('type') == 'cuda' and 'nvidia' in d.get('name', '').lower()
                                        and 'rtx' in d.get('name', '').lower()
                                        for d in observed.get('devices', [])):
            raise ValueError('NVIDIA RTX CUDA runtime observation required')
        model = verify(request.model_id)
        if model.get('model_id') != request.model_id:
            raise ValueError('Model evidence belongs to a different checkpoint')
        check()
        if not _idle(controller.client):
            raise ValueError('Engine queue is no longer idle')
        observation = {'schema': 1, 'stage': 'before_enqueue', 'runtime': observed,
                       'model': dict(model, status='local_file_matched')}
        (job_id,) = controller.store.enqueue(request, observation=observation)
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            check()
            if not runtime.owns_process():
                raise RuntimeError('Managed engine stopped; retain ledger for recovery')
            controller.run_pending()
            row = controller.store.get(job_id)
            if row['status'] == 'completed':
                if row['request'] != request or not row['prompt_id']:
                    raise ValueError('Smoke result does not match request')
                output = read(job_id)
                if (output.get('width'), output.get('height')) != (size, size):
                    raise ValueError('Unexpected smoke output size')
                check()
                evidence = {'schema': 1, 'status': 'cpu_smoke_observation' if profile == 'CPU' else 'rtx_smoke_observation',
                            'runtime': observed, 'model': model, 'request': asdict(request),
                            'job_id': job_id, 'prompt_id': row['prompt_id'], 'output': output,
                            'elapsed_seconds': round(time.monotonic() - start, 3),
                            'observed_at': datetime.now(timezone.utc).isoformat(),
                            'offline_verified': False, 'gpu_verified': False}
                break
            if row['status'] in ('failed', 'cancelled'):
                raise RuntimeError(f'{profile} smoke job did not complete')
            time.sleep(min(1, max(0, deadline - time.monotonic())))
        else:
            raise TimeoutError(f'{profile} smoke deadline reached; retain engine and ledger for recovery')
    finally:
        # Only stop our own process when every ledger job is terminal and the
        # engine queue is idle. If any check fails, leave it for reconciliation.
        check()
        if (all(row['status'] in ('completed', 'failed', 'cancelled')
                for row in controller.store.list_jobs()) and runtime.owns_process()
                and _idle(controller.client)):
            runtime.stop()
    if runtime.owns_process():
        raise RuntimeError('Smoke engine remains active; inspect retained ledger and engine')
    return evidence



def exercise_cpu_smoke(runtime, controller, request, *, observe, verify, read,
                       check, consent, timeout=3600):
    return _exercise_smoke(runtime, controller, request, observe=observe, verify=verify,
                           read=read, check=check, consent=consent, timeout=timeout, profile='CPU')


def exercise_rtx_smoke(runtime, controller, request, *, observe, verify, read,
                       check, consent, timeout=3600):
    return _exercise_smoke(runtime, controller, request, observe=observe, verify=verify,
                           read=read, check=check, consent=consent, timeout=timeout, profile='GPU')


def _run_smoke(config, evidence_parent, model_id, *, source_sha, consent=False, timeout=3600, profile):
    """Real-engine entry point: no model download, no existing ledger reuse."""
    from pathlib import Path
    from tempfile import mkdtemp
    import json
    from .binding import SessionBinding
    from .client import ComfyClient
    from .config import validate_runtime
    from .controller import JobController
    from .jobs import JobStore
    from .lease import WorkerLease
    from .models import inventory
    from .outputs import OutputStore
    from .preflight import verify_selection
    from .provenance import verify_official_sdxl, match_official_sdxl
    from .results import _verified
    from .runtime import RuntimeController
    from .runtime_evidence import runtime_evidence
    from .source_evidence import source_evidence
    from .workflow import GenerationRequest, validate_request

    if consent is not True or config.managed is not True or config.profile != profile:
        raise ValueError(f'Explicit license consent and a managed {profile} runtime are required')
    source_root = Path(__file__).resolve().parents[2]
    source_before = source_evidence(source_root, source_sha)
    config = validate_runtime(config)
    parent = Path(evidence_parent).resolve(strict=True)
    if not parent.is_dir() or str(parent.anchor).startswith(('\\\\', '//')):
        raise ValueError('Select an existing local evidence directory')
    if parent.is_relative_to(source_root):
        raise ValueError('Select an evidence directory outside the source checkout')
    size, steps = (512, 1) if profile == 'CPU' else (1024, 20)
    kind = 'cpu' if profile == 'CPU' else 'rtx'
    request = validate_request(GenerationRequest('A red cube on a white table',
                               'A red cube on a white table', '', model_id,
                               width=size, height=size, steps=steps, count=1, seed=0))
    run = Path(mkdtemp(prefix=f'nearnights-{kind}-smoke-', dir=parent))
    output = run / 'images'
    output.mkdir()
    config = replace(config, output=output)
    store = JobStore(run / 'jobs.db')
    runtime = RuntimeController(config, data_dir=run)
    client = ComfyClient(config.port, endpoint_owner=runtime.owns_endpoint)
    outputs = OutputStore(output)
    controller = JobController(client, store, runtime, outputs)

    def verify(model):
        proof = verify_selection(model, inventory(client, config), verify_official_sdxl)
        reference = match_official_sdxl(proof)
        return {'model_id': model, 'sha256': proof.sha256, 'size_bytes': proof.size_bytes,
                'revision': reference.revision, 'license_id': reference.license_id}

    def read(job_id):
        _, _, manifest, image = _verified(store, outputs, job_id)
        return {'sha256': manifest['sha256'], 'width': image.width, 'height': image.height}

    with WorkerLease(store.db):
        binding = SessionBinding(store.db, config)
        binding.bind()
        exercise = exercise_cpu_smoke if profile == 'CPU' else exercise_rtx_smoke
        evidence = exercise(runtime, controller, request,
                                      observe=lambda: runtime_evidence(runtime.probe(), profile),
                                      verify=verify, read=read, check=binding.check,
                                      consent=consent, timeout=timeout)
        binding.check()
        source_after = source_evidence(source_root, source_sha)
        if source_before != source_after:
            raise ValueError('Source or host observation changed during smoke; retain run files')
        evidence['schema'] = 2
        evidence['source'] = source_after
        with (run / f'{kind}-smoke.json').open('x', encoding='utf-8') as stream:
            json.dump(evidence, stream, ensure_ascii=False, allow_nan=False, indent=2)
    return run / f'{kind}-smoke.json'


def run_cpu_smoke(config, evidence_parent, model_id, *, source_sha, consent=False, timeout=3600):
    return _run_smoke(config, evidence_parent, model_id, source_sha=source_sha,
                      consent=consent, timeout=timeout, profile='CPU')


def run_rtx_smoke(config, evidence_parent, model_id, *, source_sha, consent=False, timeout=3600):
    return _run_smoke(config, evidence_parent, model_id, source_sha=source_sha,
                      consent=consent, timeout=timeout, profile='GPU')


def main():
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser(description='Observe one real local SDXL CPU or RTX smoke image (not a release gate).')
    parser.add_argument('--rtx', action='store_true', help='Explicit RTX CUDA 1024px/20-step observation; default CPU.')
    parser.add_argument('--source-sha', required=True, help='Exact expected clean source checkout commit (40 lowercase hex).')
    parser.add_argument('--runtime-root', type=Path, required=True)
    parser.add_argument('--evidence-dir', type=Path, required=True)
    parser.add_argument('--model-root', type=Path)
    parser.add_argument('--model', default='sd_xl_base_1.0.safetensors')
    parser.add_argument('--port', type=int, required=True)
    parser.add_argument('--timeout', type=float, default=3600)
    parser.add_argument('--accept-model-license', action='store_true', required=True,
                        help='Confirm you have reviewed and accepted the selected model license.')
    args = parser.parse_args()
    from .config import RuntimeConfig
    config = RuntimeConfig(args.runtime_root, args.port, 'GPU' if args.rtx else 'CPU', True,
                           args.evidence_dir, args.model_root)
    run = run_rtx_smoke if args.rtx else run_cpu_smoke
    print(run(config, args.evidence_dir, args.model,
                        source_sha=args.source_sha, consent=args.accept_model_license, timeout=args.timeout))


if __name__ == '__main__':
    main()
