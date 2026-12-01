import copy
import unittest
import uuid

from studio.local_ai.controller import matching_prompt
from studio.local_ai.workflow import GenerationRequest, build_workflow


class ReconcileWorkflowTypesTests(unittest.TestCase):
    def setUp(self):
        self.pid = str(uuid.uuid4())
        self.job = {'id': uuid.uuid4().hex, 'client_id': str(uuid.uuid4()),
                    'prompt_id': self.pid,
                    'request': GenerationRequest('original', 'effective', '',
                                                 'base.safetensors', 512, 512, 1, 7.0, 0)}
        self.graph = build_workflow(self.job['request'], self.job['id'], 0)

    def match(self, graph):
        return matching_prompt([0, self.pid, graph, {'client_id': self.job['client_id']}], self.job)

    def test_valid_graph_and_numeric_cfg_representation(self):
        self.assertEqual(self.match(self.graph), self.pid)
        self.graph['5']['inputs']['cfg'] = 7
        self.assertEqual(self.match(self.graph), self.pid)

    def test_equal_but_invalid_integer_types_are_not_ownership_evidence(self):
        for node, field, value in [('5', 'seed', False), ('5', 'steps', True),
                                   ('4', 'width', 512.0), ('4', 'batch_size', True),
                                   ('2', 'clip', ['1', True]), ('5', 'denoise', True)]:
            with self.subTest(node=node, field=field):
                altered = copy.deepcopy(self.graph)
                altered[node]['inputs'][field] = value
                self.assertEqual(altered, self.graph)  # Python numeric equality masks the change.
                self.assertIsNone(self.match(altered))

    def test_valid_but_different_workflow_is_not_a_match(self):
        self.graph['5']['inputs']['seed'] = 1
        self.assertIsNone(self.match(self.graph))
