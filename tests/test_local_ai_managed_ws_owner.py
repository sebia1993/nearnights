"""Managed progress must not consume frames from an unowned listener."""
from unittest import TestCase
from unittest.mock import Mock, patch
import uuid

from studio.local_ai.transport import ProgressTransport


class ManagedProgressOwnerTests(TestCase):
    def setUp(self):
        self.owner = Mock(return_value=True)
        self.client_id = str(uuid.uuid4())
        self.consume = Mock()
        self.connection = Mock()
        self.connection.recv.side_effect = TimeoutError
        factory = patch('studio.local_ai.transport.connect', return_value=self.connection)
        self.connect = factory.start()
        self.addCleanup(factory.stop)

    def transport(self):
        transport = ProgressTransport(8188, endpoint_owner=self.owner)
        self.addCleanup(transport.close)
        return transport

    def test_unowned_listener_never_connects(self):
        self.owner.return_value = False
        self.assertFalse(self.transport().poll(self.client_id, self.consume))
        self.connect.assert_not_called()
        self.consume.assert_not_called()

    def test_lost_during_handshake_closes_without_read(self):
        self.owner.side_effect = [True, False]
        self.assertFalse(self.transport().poll(self.client_id, self.consume))
        self.connection.close.assert_called_once()
        self.connection.recv.assert_not_called()
        self.consume.assert_not_called()

    def test_lost_during_receive_discards_frame(self):
        transport = self.transport()
        def receive(**kwargs):
            self.owner.return_value = False
            return 'untrusted progress'
        self.connection.recv.side_effect = receive
        self.assertFalse(transport.poll(self.client_id, self.consume))
        self.consume.assert_not_called()
        self.connection.close.assert_called_once()

    def test_loss_on_timeout_is_not_connected(self):
        transport = self.transport()
        def receive(**kwargs):
            self.owner.return_value = False
            raise TimeoutError
        self.connection.recv.side_effect = receive
        self.assertFalse(transport.poll(self.client_id, self.consume))
        self.connection.close.assert_called_once()

    def test_existing_connection_lost_then_reconnects_when_owned(self):
        transport = self.transport()
        self.assertTrue(transport.poll(self.client_id, self.consume))
        self.owner.return_value = False
        self.assertFalse(transport.poll(self.client_id, self.consume))
        self.connection.recv.assert_called_once()
        self.connection.close.assert_called_once()
        self.owner.return_value = True
        self.connection.recv.side_effect = ['trusted progress', TimeoutError()]
        self.assertTrue(transport.poll(self.client_id, self.consume))
        self.assertEqual(self.connect.call_count, 2)
        self.consume.assert_called_once_with('trusted progress')

    def test_invalid_callback_and_non_boolean_owner(self):
        with self.assertRaises(ValueError):
            ProgressTransport(8188, endpoint_owner=True)
        self.owner.return_value = 1
        self.assertFalse(self.transport().poll(self.client_id, self.consume))
        self.connect.assert_not_called()
