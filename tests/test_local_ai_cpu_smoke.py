import unittest
from dataclasses import dataclass, asdict
from types import SimpleNamespace
from unittest.mock import Mock

from studio.local_ai.cpu_smoke import exercise_cpu_smoke


@dataclass(frozen=True)
class Request:
    model_id: str = 'sd_xl_base_1.0.safetensors'
    width: int = 512
    height: int = 512
    steps: int = 1
    count: int = 1
    seed: int = 0
    cfg: float = 7.0


class SmokeTests(unittest.TestCase):
    def setUp(self):
        self.request = Request()
        self.runtime = Mock()
        self.runtime.config = SimpleNamespace(managed=True, profile='CPU')
        self.runtime.owns_process.return_value = False
        self.runtime.start.side_effect = lambda: setattr(self.runtime.owns_process, 'return_value', True)
        self.runtime.stop.side_effect = lambda: setattr(self.runtime.owns_process, 'return_value', False)
        self.controller = Mock()
        self.row = dict(id='job', status='completed', request=self.request,
                        output_path='image.png', prompt_id='prompt')
        self.controller.store.list_jobs.side_effect = [[], [self.row]]
        self.controller.store.enqueue.return_value = ['job']
        self.controller.store.get.return_value = self.row
        self.controller.client.queue.return_value = dict(queue_running=[], queue_pending=[])
        self.observe = Mock(return_value={'profile': 'CPU'})
        self.verify = Mock(return_value={'model_id': self.request.model_id})
        self.read = Mock(return_value={'sha256': 'a'*64, 'width': 512, 'height': 512})
        self.check = Mock()

    def run_smoke(self, **kwargs):
        return exercise_cpu_smoke(self.runtime, self.controller, self.request,
                                  observe=self.observe, verify=self.verify,
                                  read=self.read, check=self.check,
                                  consent=kwargs.pop('consent', True), **kwargs)

    def test_fixed_smoke_returns_observation_after_cleanup(self):
        evidence = self.run_smoke()
        self.assertEqual(evidence['status'], 'cpu_smoke_observation')
        self.assertEqual(evidence['output']['sha256'], 'a'*64)
        self.controller.store.enqueue.assert_called_once_with(
            self.request, observation={'schema': 1, 'stage': 'before_enqueue',
                                       'runtime': {'profile': 'CPU'},
                                       'model': {'model_id': self.request.model_id, 'status': 'local_file_matched'}})
        self.runtime.stop.assert_called_once()
        self.verify.assert_called_once_with(self.request.model_id)
        self.read.assert_called_once_with('job')
        self.assertEqual(evidence['request'], asdict(self.request))

    def test_no_consent_no_engine_start(self):
        with self.assertRaises(ValueError):
            self.run_smoke(consent=False)
        self.runtime.start.assert_not_called()

    def test_gpu_not_accepted(self):
        self.runtime.config.profile = 'GPU'
        with self.assertRaises(ValueError):
            self.run_smoke()
        self.runtime.start.assert_not_called()

    def test_nonempty_ledger_not_touched(self):
        self.controller.store.list_jobs.side_effect = [[self.row]]
        with self.assertRaises(ValueError):
            self.run_smoke()
        self.runtime.start.assert_not_called()

    def test_failed_verification_never_submits(self):
        self.verify.side_effect = ValueError('bad hash')
        self.controller.store.list_jobs.side_effect = [[], []]
        with self.assertRaises(ValueError):
            self.run_smoke()
        self.controller.store.enqueue.assert_not_called()
        self.runtime.stop.assert_called_once()

    def test_unknown_timeout_retains_owned_engine_and_ledger(self):
        self.row['status'] = 'unknown'
        with self.assertRaises(TimeoutError):
            self.run_smoke(timeout=0.000001)
        self.runtime.stop.assert_not_called()
        self.controller.store.enqueue.assert_called_once()

    def test_foreign_engine_queue_not_used(self):
        self.controller.client.queue.return_value['queue_pending'] = ['other']
        self.controller.store.list_jobs.side_effect = [[], []]
        with self.assertRaises(ValueError):
            self.run_smoke()
        self.controller.store.enqueue.assert_not_called()
        self.runtime.stop.assert_not_called()

    def test_unverified_output_fails(self):
        self.read.side_effect = ValueError('corrupt PNG')
        with self.assertRaises(ValueError):
            self.run_smoke()
        self.runtime.stop.assert_called_once()
