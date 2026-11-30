from dataclasses import dataclass
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from studio.local_ai.cpu_smoke import exercise_cpu_smoke, exercise_rtx_smoke


@dataclass(frozen=True)
class Request:
    model_id: str = 'base.safetensors'
    width: int = 1024
    height: int = 1024
    steps: int = 20
    count: int = 1
    seed: int = 0
    cfg: float = 7.0


class RtxSmokeTests(unittest.TestCase):
    def setUp(self):
        self.req = Request()
        self.runtime = Mock()
        self.runtime.config = SimpleNamespace(managed=True, profile='GPU')
        self.runtime.owns_process.return_value = False
        self.runtime.start.side_effect = lambda: setattr(self.runtime.owns_process, 'return_value', True)
        self.runtime.stop.side_effect = lambda: setattr(self.runtime.owns_process, 'return_value', False)
        self.controller = Mock()
        self.row = dict(status='completed', request=self.req, prompt_id='prompt')
        self.controller.store.list_jobs.side_effect = [[], [self.row]]
        self.controller.store.enqueue.return_value = ['job']
        self.controller.store.get.return_value = self.row
        self.controller.client.queue.return_value = dict(queue_running=[], queue_pending=[])
        self.observe = Mock(return_value={'profile': 'GPU', 'devices': [{'type': 'cuda', 'name': 'NVIDIA GeForce RTX 4060'}]})
        self.verify = Mock(return_value={'model_id': self.req.model_id})
        self.read = Mock(return_value={'sha256': 'a'*64, 'width': 1024, 'height': 1024})

    def run_smoke(self, fn=exercise_rtx_smoke):
        return fn(self.runtime, self.controller, self.req, observe=self.observe,
                  verify=self.verify, read=self.read, check=Mock(), consent=True)

    def test_rtx_observation_is_not_verified_gpu(self):
        result = self.run_smoke()
        self.assertEqual(result['status'], 'rtx_smoke_observation')
        self.assertFalse(result['gpu_verified'])
        self.assertFalse(result['offline_verified'])
        self.runtime.stop.assert_called_once()
        self.controller.store.enqueue.assert_called_once()

    def test_cpu_entry_point_still_rejects_gpu(self):
        with self.assertRaises(ValueError):
            self.run_smoke(exercise_cpu_smoke)
        self.runtime.start.assert_not_called()

    def test_non_rtx_cuda_rejected_before_enqueue(self):
        self.observe.return_value['devices'][0]['name'] = 'NVIDIA GeForce GTX 1660'
        self.controller.store.list_jobs.side_effect = [[], []]
        with self.assertRaises(ValueError):
            self.run_smoke()
        self.controller.store.enqueue.assert_not_called()
        self.runtime.stop.assert_called_once()

    def test_wrong_backend_rejected_before_enqueue(self):
        self.observe.return_value['devices'][0]['type'] = 'xpu'
        self.controller.store.list_jobs.side_effect = [[], []]
        with self.assertRaises(ValueError):
            self.run_smoke()
        self.controller.store.enqueue.assert_not_called()

    def test_wrong_size_output_rejected(self):
        self.read.return_value['width'] = 512
        with self.assertRaises(ValueError):
            self.run_smoke()
        self.runtime.stop.assert_called_once()

    def test_foreign_queue_not_interrupted(self):
        self.controller.client.queue.return_value['queue_pending'] = ['other']
        self.controller.store.list_jobs.side_effect = [[], []]
        with self.assertRaises(ValueError):
            self.run_smoke()
        self.controller.store.enqueue.assert_not_called()
        self.runtime.stop.assert_not_called()
