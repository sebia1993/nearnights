from dataclasses import replace
import unittest
import uuid

from studio.local_ai.workflow import GenerationRequest, validate_request, build_workflow, validate_workflow
from studio.local_ai.models import checkpoint_names


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.request = GenerationRequest('한글 원문', 'A blue chip; __import__("os")', 'blurry',
                                         'SDXL/sd_xl_base_1.0.safetensors', 1024, 1024, 20, 7.0, 10, 4)
        self.job = uuid.uuid4().hex

    def test_fixed_core_workflow_and_verbatim_prompt(self):
        workflow = build_workflow(self.request, self.job, 12)
        self.assertEqual({n['class_type'] for n in workflow.values()}, {
            'CheckpointLoaderSimple', 'CLIPTextEncode', 'EmptyLatentImage', 'KSampler', 'VAEDecode', 'SaveImage'})
        self.assertEqual(workflow['2']['inputs']['text'], self.request.prompt_effective)
        self.assertEqual(workflow['3']['inputs']['text'], self.request.negative)
        self.assertEqual(workflow['4']['inputs']['batch_size'], 1)
        self.assertEqual(workflow['5']['inputs']['seed'], 12)
        self.assertEqual(workflow['5']['inputs']['sampler_name'], 'euler')
        self.assertEqual(workflow['5']['inputs']['scheduler'], 'normal')
        self.assertEqual(workflow['7']['inputs']['filename_prefix'], f'nearnights/{self.job}/image')
        self.assertEqual(validate_workflow(workflow), self.request.model_id)

    def test_request_bounds(self):
        for changes in ({'width': 513}, {'height': 1600}, {'steps': 0}, {'steps': 51}, {'cfg': float('nan')},
                        {'cfg': 16}, {'seed': -1}, {'seed': 2**64-1}, {'count': 101}, {'width': True},
                        {'prompt_effective': ' '}, {'model_id': '../other.safetensors'}, {'model_id': 'a.ckpt'},
                        {'model_id': 'C:/a.safetensors'}, {'model_id': '\\\\server\\model.safetensors'}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                validate_request(replace(self.request, **changes))
        self.assertEqual(validate_request(replace(self.request, width=1536, height=1536, count=1, seed=2**64-1)).width, 1536)

    def test_reject_arbitrary_nodes_and_mutated_links(self):
        workflow = build_workflow(self.request, self.job, 10)
        workflow['8'] = {'class_type': 'UnapprovedNode', 'inputs': {}}
        with self.assertRaises(ValueError):
            validate_workflow(workflow)
        workflow = build_workflow(self.request, self.job, 10)
        workflow['5']['inputs']['model'] = ['3', 0]
        with self.assertRaises(ValueError):
            validate_workflow(workflow)
        with self.assertRaises(ValueError):
            build_workflow(self.request, '../outside', 10)

    def test_inventory_excludes_unsafe_checkpoint_names(self):
        names = ['SDXL/base.safetensors', 'Windows\\base.safetensors', 'model.ckpt', '../bad.safetensors', 'C:\\bad.safetensors', 'bad.exe']
        info = {'CheckpointLoaderSimple': {'input': {'required': {'ckpt_name': [names]}}}}
        self.assertEqual(checkpoint_names(info), ['SDXL/base.safetensors', 'Windows\\base.safetensors'])


if __name__ == '__main__':
    unittest.main()
