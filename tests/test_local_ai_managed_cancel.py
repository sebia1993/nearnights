from hashlib import sha1
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch
from studio.local_ai.managed_cancel import reviewed_sources_match, request_running_cancel


class ManagedCancelTests(unittest.TestCase):
    def test_source_matches_and_change_rejected(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            path = root / 'server.py'
            raw = b'example\n'
            digest = sha1(b'blob 8\0' + raw).hexdigest()
            with patch('studio.local_ai.managed_cancel.REVIEWED_BLOBS', {'server.py': digest}):
                path.write_bytes(raw)
                self.assertTrue(reviewed_sources_match(root))
                path.write_bytes(b'example\r\n')
                self.assertTrue(reviewed_sources_match(root))
                path.write_bytes(b'changed\n')
                self.assertFalse(reviewed_sources_match(root))
                path.unlink()
                self.assertFalse(reviewed_sources_match(root))

    def test_unproved_runtime_never_sends(self):
        client = Mock(port=8188)
        for runtime in (None, object(), Mock(can_cancel_running=Mock(return_value=False)), Mock(can_cancel_running=Mock(return_value=1))):
            with self.subTest(runtime=runtime):
                attempted = set()
                self.assertFalse(request_running_cancel(runtime, client, 'id', attempted))
                self.assertEqual(attempted, set())
        client.cancel_managed.assert_not_called()

    def test_one_exact_request_even_after_noop_or_error(self):
        runtime = Mock(can_cancel_running=Mock(return_value=True))
        for result in (False, True, RuntimeError('lost response')):
            client = Mock(port=8188)
            attempted = set()
            if isinstance(result, Exception):
                client.cancel_managed.side_effect = result
                with self.assertRaises(RuntimeError):
                    request_running_cancel(runtime, client, 'id', attempted)
            else:
                client.cancel_managed.return_value = result
                self.assertTrue(request_running_cancel(runtime, client, 'id', attempted))
            self.assertEqual(attempted, {'id'})
            self.assertFalse(request_running_cancel(runtime, client, 'id', attempted))
            client.cancel_managed.assert_called_once_with('id')
        runtime.can_cancel_running.assert_called_with(8188)
