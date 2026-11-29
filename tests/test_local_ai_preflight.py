"""Selected-model preflight tests; synthetic proof, never real inference."""
from types import SimpleNamespace as Row
from unittest import TestCase
from unittest.mock import Mock

from studio.local_ai.preflight import verify_selection
from studio.local_ai.provenance import SDXL_BASE_REFERENCE as REF


class PreflightTests(TestCase):
    def setUp(self):
        self.candidate = Row(model_id='base.safetensors', status='local_candidate')
        self.proof = Row(model_id=self.candidate.model_id, status='local_file_matched',
                         sha256=REF.sha256, size_bytes=REF.size_bytes)
        self.verify = Mock(return_value=self.proof)

    def test_exact_selected_candidate_only(self):
        other = Row(model_id='other.safetensors', status='local_candidate')
        self.assertIs(verify_selection(self.candidate.model_id, [other, self.candidate], self.verify), self.proof)
        self.verify.assert_called_once_with(self.candidate)

    def test_missing_ambiguous_unsafe_or_duplicate_rejected_before_hashing(self):
        for rows in ([], [self.candidate, self.candidate],
                     [Row(model_id=self.candidate.model_id, status='ambiguous')],
                     [Row(model_id=self.candidate.model_id, status='unsafe')],
                     [Row(model_id=self.candidate.model_id, status='missing')]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                verify_selection(self.candidate.model_id, rows, self.verify)
        self.verify.assert_not_called()

    def test_proof_for_other_identifier_rejected(self):
        self.proof.model_id = 'other.safetensors'
        with self.assertRaises(ValueError):
            verify_selection(self.candidate.model_id, [self.candidate], self.verify)

    def test_wrong_digest_rejected(self):
        self.proof.sha256 = '0' * 64
        with self.assertRaises(ValueError):
            verify_selection(self.candidate.model_id, [self.candidate], self.verify)

    def test_verifier_failure_propagates(self):
        self.verify.side_effect = OSError('disconnected')
        with self.assertRaises(OSError):
            verify_selection(self.candidate.model_id, [self.candidate], self.verify)
