import copy
import unittest
import uuid

from studio.local_ai.batch_review import check_batch_records


def fixture():
    rows, observations, manifests = [], {}, {}
    batch = uuid.uuid4().hex
    observation = {'schema': 1, 'stage': 'before_batch_enqueue',
                   'runtime': {}, 'model': {'status': 'local_file_matched'}}
    for i in range(4):
        job, prompt, client = uuid.uuid4().hex, str(uuid.uuid4()), str(uuid.uuid4())
        request = dict(prompt_original='test', prompt_effective='test', negative='',
                       model_id='sdxl.safetensors', width=1024, height=1024,
                       steps=20, cfg=7, seed=42+i, count=1)
        row = dict(id=job, batch_id=batch, prompt_id=prompt, client_id=client,
                   ordinal=i+1, status='completed', cancel_requested=0, retry_of=None,
                   error=None, request=request, created_at='2026-12-01T00:00:00Z',
                   output_path=f'E:/test/{job}/image.png')
        rows.append(row)
        observations[job] = copy.deepcopy(observation)
        manifests[job] = dict(schema=1, status='completed', job_id=job,
                              batch_id=batch, prompt_id=prompt, request=copy.deepcopy(request),
                              created_at=row['created_at'], observation=copy.deepcopy(observation),
                              sampler='euler', scheduler='normal', sha256='a'*64,
                              thumbnail_sha256='b'*64)
    return rows, observations, manifests


class BatchReviewTests(unittest.TestCase):
    def test_completed_batch_consistency_only(self):
        result = check_batch_records(*fixture(), first_seed=42)
        self.assertEqual(result['status'], 'batch_records_consistent_only')
        self.assertEqual([x['seed'] for x in result['jobs']], [42, 43, 44, 45])
        for flag in ('actual_inference_verified', 'serial_execution_verified',
                     'gpu_verified', 'offline_verified', 'release_verified'):
            self.assertIs(result[flag], False)

    def test_wrong_count_and_unfinished_rejected(self):
        rows, obs, manifests = fixture()
        with self.assertRaises(ValueError):
            check_batch_records(rows[:-1], obs, manifests, first_seed=42)
        rows[0]['status'] = 'unknown'
        with self.assertRaises(ValueError):
            check_batch_records(rows, obs, manifests, first_seed=42)

    def test_wrong_seed_type_or_order_rejected(self):
        for value in (43, 42.0, True):
            with self.subTest(value=value):
                rows, obs, manifests = fixture()
                rows[0]['request']['seed'] = value
                manifests[rows[0]['id']]['request']['seed'] = value
                with self.assertRaises(ValueError):
                    check_batch_records(rows, obs, manifests, first_seed=42)
        rows, obs, manifests = fixture()
        with self.assertRaises(ValueError):
            check_batch_records(rows[::-1], obs, manifests, first_seed=42)

    def test_duplicate_identity_and_path_rejected(self):
        rows, obs, manifests = fixture()
        rows[1]['client_id'] = rows[0]['client_id']
        with self.assertRaises(ValueError):
            check_batch_records(rows, obs, manifests, first_seed=42)
        rows, obs, manifests = fixture()
        rows[0]['output_path'] = 'E:/test/other/image.png'
        with self.assertRaises(ValueError):
            check_batch_records(rows, obs, manifests, first_seed=42)

    def test_different_request_and_observation_rejected(self):
        for key in ('request', 'observation'):
            with self.subTest(key=key):
                rows, obs, manifests = fixture()
                job = rows[1]['id']
                if key == 'request':
                    rows[1]['request']['prompt_effective'] = 'changed'
                    manifests[job]['request']['prompt_effective'] = 'changed'
                else:
                    obs[job]['runtime']['version'] = 'changed'
                    manifests[job]['observation']['runtime']['version'] = 'changed'
                with self.assertRaises(ValueError):
                    check_batch_records(rows, obs, manifests, first_seed=42)

    def test_manifest_mismatch_and_seed_overflow_rejected(self):
        rows, obs, manifests = fixture()
        manifests[rows[0]['id']]['request']['count'] = True
        with self.assertRaises(ValueError):
            check_batch_records(rows, obs, manifests, first_seed=42)
        with self.assertRaises(ValueError):
            check_batch_records(*fixture(), first_seed=2**64-2)
