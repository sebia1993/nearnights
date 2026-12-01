import unittest
from unittest.mock import Mock
from studio.local_ai.unknown_recovery import recheck_unknown, recovery_guidance


class UnknownRecoveryTests(unittest.TestCase):
    def controller(self, status='unknown', active='job'):
        controller = Mock()
        controller.store.get.return_value = {'id': 'job', 'status': status, 'cancel_requested': False}
        controller._active.return_value = {'id': active, 'status': status}
        return controller

    def test_recheck_only_selected_unknown_and_returns_fresh_state(self):
        ctrl = self.controller()
        ctrl.store.get.side_effect = [{'id': 'job', 'status': 'unknown'}, {'id': 'job', 'status': 'completed'}]
        self.assertEqual(recheck_unknown(ctrl, 'job')['status'], 'completed')
        ctrl.reconcile.assert_called_once_with()
        ctrl.run_pending.assert_not_called()
        ctrl.retry.assert_not_called()

    def test_wrong_state_or_active_job_never_reconciles(self):
        for status, active in [('running', 'job'), ('unknown', 'other'), ('completed', 'job')]:
            with self.subTest(status=status, active=active):
                ctrl = self.controller(status, active)
                with self.assertRaises(ValueError):
                    recheck_unknown(ctrl, 'job')
                ctrl.reconcile.assert_not_called()

    def test_unknown_remains_unknown_without_evidence(self):
        ctrl = self.controller()
        self.assertEqual(recheck_unknown(ctrl, 'job')['status'], 'unknown')
        ctrl.run_pending.assert_not_called()
        ctrl.retry.assert_not_called()

    def test_guidance_does_not_echo_untrusted_error_or_allow_retry(self):
        row = {'status': 'unknown', 'error': 'private prompt / secret', 'cancel_requested': True}
        result = recovery_guidance(row)
        self.assertIn('자동 재전송 금지', result)
        self.assertIn('취소', result)
        self.assertNotIn('private prompt', result)
        self.assertEqual(recovery_guidance(None), '')
        self.assertEqual(recovery_guidance({'status': 'completed'}), '')

    def test_guidance_distinguishes_known_recovery_causes(self):
        for error, expected in [('Output retrieval or storage failed; recover without regeneration', '저장'),
                                ('Engine connection lost; awaiting reconciliation', '연결'),
                                ('No unique matching engine record; do not resubmit', '이력'),
                                ('Submission uncertain; reconcile before retry', '전송')]:
            with self.subTest(error=error):
                self.assertIn(expected, recovery_guidance({'status': 'unknown', 'error': error}))

    def test_definite_memory_and_device_failure_guidance_is_static(self):
        from studio.local_ai.execution_failure import OOM, DEVICE, HALTED
        for status, reason in [('failed', OOM), ('failed', DEVICE), ('cancelled', HALTED)]:
            message = recovery_guidance({'status': status, 'error': reason})
            self.assertIn('수동 재시도', message)
            self.assertTrue('배치' in message)
        self.assertEqual(recovery_guidance({'status': 'failed', 'error': 'private prompt'}), '')

if __name__ == '__main__':
    unittest.main()
