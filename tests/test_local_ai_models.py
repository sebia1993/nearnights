"""Read-only local checkpoint inventory; fixture files are NOT real SDXL weights."""
from hashlib import sha256
import json
import os
from types import SimpleNamespace
from unittest.mock import patch
from pathlib import Path
import tempfile
import unittest

from studio.local_ai.config import RuntimeConfig
from studio.local_ai.models import inventory, verify_checkpoint, write_extra_model_paths


def checkpoint_bytes():
    header = json.dumps({'tensor': {'dtype': 'F32', 'shape': [1], 'data_offsets': [0, 4]}}).encode('utf-8')
    return len(header).to_bytes(8, 'little') + header + b'\x00' * 4


class ClientFixture:
    def __init__(self, names):
        self.names = names

    def object_info(self):
        return {'CheckpointLoaderSimple': {'input': {'required': {'ckpt_name': [self.names]}}}}


class ModelInventoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.install = self.root / 'ComfyUI Portable'
        python = self.install / 'python_embeded' / 'python.exe'
        main = self.install / 'ComfyUI' / 'main.py'
        for path in (python, main):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
        self.checkpoints = main.parent / 'models' / 'checkpoints'
        self.checkpoints.mkdir(parents=True)
        self.external = self.root / '외장 모델'
        self.external.mkdir()
        self.output = self.root / 'output'
        self.output.mkdir()
        self.config = RuntimeConfig(self.install, 8188, 'CPU', True, self.output)
        self.model = self.checkpoints / 'SDXL' / 'base.safetensors'
        self.model.parent.mkdir()
        self.raw = checkpoint_bytes()
        self.model.write_bytes(self.raw)

    def test_inventory_uses_engine_ids_and_explicit_local_roots(self):
        ext = self.external / 'other.safetensors'
        ext.write_bytes(self.raw)
        client = ClientFixture(['SDXL\\base.safetensors', 'other.safetensors', 'missing.safetensors', '../bad.safetensors', 'bad.ckpt'])
        rows = inventory(client, self.config, extra_roots=(self.external,))
        self.assertEqual([m.model_id for m in rows], ['SDXL\\base.safetensors', 'other.safetensors', 'missing.safetensors'])
        self.assertEqual((rows[0].status, rows[0].path), ('local_candidate', self.model))
        self.assertEqual(rows[1].path, ext)
        self.assertEqual((rows[2].status, rows[2].path), ('missing', None))
        self.assertEqual(rows[0].size_bytes, len(self.raw))
        self.assertEqual(self.model.read_bytes(), self.raw)

    def test_duplicate_model_id_is_not_silently_resolved(self):
        other = self.external / 'SDXL' / 'base.safetensors'
        other.parent.mkdir()
        other.write_bytes(self.raw)
        row = inventory(ClientFixture(['SDXL/base.safetensors']), self.config, extra_roots=(self.external,))[0]
        self.assertEqual((row.status, row.path), ('ambiguous', None))
        with self.assertRaises(ValueError):
            verify_checkpoint(row, sha256(self.raw).hexdigest())

    def test_external_server_does_not_assume_managed_installation(self):
        config = RuntimeConfig(self.install, 8188, 'CPU', False, self.output)
        row = inventory(ClientFixture(['SDXL/base.safetensors']), config)[0]
        self.assertEqual((row.status, row.path), ('missing', None))
        row = inventory(ClientFixture(['SDXL/base.safetensors']), config, extra_roots=(self.checkpoints,))[0]
        self.assertEqual(row.status, 'local_candidate')

    def test_missing_explicit_root_is_not_recreated(self):
        self.external.rmdir()
        with self.assertRaises(ValueError):
            inventory(ClientFixture(['base.safetensors']), self.config, extra_roots=(self.external,))
        self.assertFalse(self.external.exists())

    def test_streaming_digest_and_expected_checksum(self):
        row = inventory(ClientFixture(['SDXL/base.safetensors']), self.config)[0]
        proof = verify_checkpoint(row, sha256(self.raw).hexdigest())
        self.assertEqual((proof.model_id, proof.sha256, proof.size_bytes), (row.model_id, sha256(self.raw).hexdigest(), len(self.raw)))
        self.assertEqual(proof.status, 'local_file_matched')
        with self.assertRaises(ValueError):
            verify_checkpoint(row, '0' * 64)
        with self.assertRaises(ValueError):
            verify_checkpoint(row, 'not-a-digest')

    def test_stable_path_and_handle_metadata_disagreement_is_not_a_change(self):
        # Simulate a platform where the path and descriptor timestamp representations differ.
        real_fstat = os.fstat

        def descriptor_stat(fd):
            st = real_fstat(fd)
            return SimpleNamespace(st_dev=st.st_dev, st_ino=st.st_ino, st_mode=st.st_mode,
                                   st_size=st.st_size, st_mtime_ns=st.st_mtime_ns,
                                   st_ctime_ns=st.st_ctime_ns + 100)

        with patch('studio.local_ai.models.os.fstat', side_effect=descriptor_stat):
            row = inventory(ClientFixture(['SDXL/base.safetensors']), self.config)[0]
            proof = verify_checkpoint(row, sha256(self.raw).hexdigest())
        self.assertEqual(proof.status, 'local_file_matched')

    def test_descriptor_change_during_hash_is_rejected(self):
        row = inventory(ClientFixture(['SDXL/base.safetensors']), self.config)[0]
        real_fstat = os.fstat
        calls = 0

        def descriptor_stat(fd):
            nonlocal calls
            calls += 1
            st = real_fstat(fd)
            return SimpleNamespace(st_dev=st.st_dev, st_ino=st.st_ino, st_mode=st.st_mode,
                                   st_size=st.st_size, st_mtime_ns=st.st_mtime_ns + (100 if calls > 1 else 0),
                                   st_ctime_ns=st.st_ctime_ns)

        with patch('studio.local_ai.models.os.fstat', side_effect=descriptor_stat):
            with self.assertRaisesRegex(ValueError, 'changed during verification'):
                verify_checkpoint(row, sha256(self.raw).hexdigest())

    def test_same_size_replacement_requires_refresh_even_with_matching_hash(self):
        row = inventory(ClientFixture(['SDXL/base.safetensors']), self.config)[0]
        replacement = self.model.with_name('replacement.safetensors')
        replacement.write_bytes(self.raw)
        os.replace(replacement, self.model)
        with self.assertRaisesRegex(ValueError, 'changed; refresh inventory'):
            verify_checkpoint(row, sha256(self.raw).hexdigest())

    def test_invalid_safetensors_header_is_rejected_even_when_digest_matches(self):
        raw = b'not a safetensors file'
        self.model.write_bytes(raw)
        row = inventory(ClientFixture(['SDXL/base.safetensors']), self.config)[0]
        with self.assertRaises(ValueError):
            verify_checkpoint(row, sha256(raw).hexdigest())

    def test_changed_file_after_inventory_requires_refresh(self):
        row = inventory(ClientFixture(['SDXL/base.safetensors']), self.config)[0]
        self.model.write_bytes(self.raw + b'x')
        with self.assertRaises(ValueError):
            verify_checkpoint(row, sha256(self.raw + b'x').hexdigest())

    def test_extra_paths_new_config_only_preserves_existing_files(self):
        dest = self.root / 'runtime' / 'nearnights-extra-model-paths.yaml'
        dest.parent.mkdir()
        original = self.install / 'ComfyUI' / 'extra_model_paths.yaml'
        original.write_text('existing: keep', encoding='utf-8')
        self.assertEqual(write_extra_model_paths(dest, self.external), dest)
        data = json.loads(dest.read_text(encoding='utf-8'))
        self.assertEqual(Path(data['nearnights']['base_path']), self.external)
        self.assertEqual(data['nearnights']['checkpoints'], '.')
        self.assertEqual(original.read_text(encoding='utf-8'), 'existing: keep')
        with self.assertRaises(FileExistsError):
            write_extra_model_paths(dest, self.checkpoints)
        self.assertEqual(json.loads(dest.read_text(encoding='utf-8')), data)


    def test_configured_model_root_is_inventory_candidate_and_deduplicated(self):
        from dataclasses import replace
        ext = self.external / 'external.safetensors'
        ext.write_bytes(self.raw)
        config = replace(self.config, checkpoint_root=self.external)
        row = inventory(ClientFixture(['external.safetensors']), config, extra_roots=(self.external,))[0]
        self.assertEqual((row.status, row.path), ('local_candidate', ext))


    def test_official_reference_rejects_small_same_named_fixture(self):
        from studio.local_ai.provenance import SDXL_BASE_REFERENCE, verify_official_sdxl
        named = self.checkpoints / SDXL_BASE_REFERENCE.filename
        named.write_bytes(self.raw)
        row = inventory(ClientFixture([named.name]), self.config)[0]
        with self.assertRaisesRegex(ValueError, 'size does not match'):
            verify_official_sdxl(row)
        self.assertEqual(named.read_bytes(), self.raw)

    def test_official_reference_uses_existing_read_only_verifier(self):
        from dataclasses import replace
        from studio.local_ai.models import ModelVerification
        from studio.local_ai.provenance import SDXL_BASE_REFERENCE, verify_official_sdxl
        ref = SDXL_BASE_REFERENCE
        row = inventory(ClientFixture(['SDXL/base.safetensors']), self.config)[0]
        # Only a synthetic adapter test; no real model digest or inference.
        candidate = replace(row, size_bytes=ref.size_bytes)
        proof = ModelVerification(candidate.model_id, ref.sha256, ref.size_bytes)
        with patch('studio.local_ai.models.verify_checkpoint', return_value=proof) as verifier:
            self.assertIs(verify_official_sdxl(candidate), proof)
            verifier.assert_called_once_with(candidate, ref.sha256)
        with patch('studio.local_ai.models.verify_checkpoint', return_value=replace(proof, sha256='0' * 64)):
            with self.assertRaises(ValueError):
                verify_official_sdxl(candidate)


if __name__ == '__main__':
    unittest.main()
