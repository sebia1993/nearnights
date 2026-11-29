"""Published reference metadata, not real model weights or inference evidence."""
from dataclasses import FrozenInstanceError
from types import SimpleNamespace
import unittest

from studio.local_ai.provenance import SDXL_BASE_REFERENCE, match_official_sdxl


class ProvenanceTests(unittest.TestCase):
    def test_exact_publisher_reference(self):
        ref = SDXL_BASE_REFERENCE
        self.assertEqual(ref.filename, 'sd_xl_base_1.0.safetensors')
        self.assertEqual(ref.revision, 'f298da3c058bd8f1f1c62f3ecfa775244a243897')
        self.assertEqual(ref.sha256, '31e35c80fc4829d14f90153f4c74cd59c90b779f6afe05a74cd6120b893f7e5b')
        self.assertEqual(ref.size_bytes, 6938078334)
        self.assertEqual(ref.license_id, 'CreativeML Open RAIL++-M')
        self.assertIn(ref.revision, ref.source_url)
        self.assertIn(ref.revision, ref.license_url)
        with self.assertRaises(FrozenInstanceError):
            ref.size_bytes = 1

    def test_match_requires_exact_size_and_digest(self):
        ref = SDXL_BASE_REFERENCE
        self.assertIs(match_official_sdxl(SimpleNamespace(sha256=ref.sha256, size_bytes=ref.size_bytes, status='local_file_matched')), ref)
        for digest, size, status in (
            ('0' * 64, ref.size_bytes, 'local_file_matched'),
            (ref.sha256, ref.size_bytes - 1, 'local_file_matched'),
            (ref.sha256, float(ref.size_bytes), 'local_file_matched'),
            (ref.sha256, ref.size_bytes, 'unverified'),
        ):
            with self.subTest(digest=digest, size=size, status=status), self.assertRaises(ValueError):
                match_official_sdxl(SimpleNamespace(sha256=digest, size_bytes=size, status=status))

    def test_missing_proof_fails_closed(self):
        for value in (None, {}, SimpleNamespace(sha256=SDXL_BASE_REFERENCE.sha256)):
            with self.subTest(value=value), self.assertRaises(ValueError):
                match_official_sdxl(value)


if __name__ == '__main__':
    unittest.main()
