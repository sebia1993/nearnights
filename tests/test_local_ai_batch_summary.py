import unittest

from studio.local_ai.batch_summary import selected_batch_summary


def row(job_id, batch_id, status):
    return dict(id=job_id, batch_id=batch_id, status=status)


class BatchSummaryTests(unittest.TestCase):
    def test_selected_batch_excludes_other_batches(self):
        rows = [row('a', 'batch-one', 'completed'), row('b', 'batch-one', 'queued'),
                row('c', 'batch-two', 'completed')]
        self.assertEqual(selected_batch_summary(rows, 'b'),
                         '선택 배치 batch-one · 완료 1/2 · 대기 1 · 실행 0 · 실패 0 · 취소 0 · 확인 필요 0')

    def test_unknown_and_cancellation_never_count_as_completed(self):
        statuses = ('completed', 'queued', 'submitted', 'running', 'failed', 'cancelled', 'unknown')
        rows = [row(str(i), 'batch', status) for i, status in enumerate(statuses)]
        self.assertEqual(selected_batch_summary(rows, '6'),
                         '선택 배치 batch · 완료 1/7 · 대기 1 · 실행 2 · 실패 1 · 취소 1 · 확인 필요 1')

    def test_retry_is_separate_batch(self):
        rows = [row('old', 'original', 'failed'),
                dict(row('new', 'retry', 'completed'), retry_of='old')]
        self.assertIn('완료 0/1', selected_batch_summary(rows, 'old'))
        self.assertIn('완료 1/1', selected_batch_summary(rows, 'new'))

    def test_missing_selection_or_batch_is_not_inferred(self):
        rows = [row('a', 'batch', 'completed'), dict(id='b', status='completed')]
        for selected in (None, 'missing', 'b'):
            self.assertEqual(selected_batch_summary(rows, selected), '작업 선택 시 배치별 진행률 표시')

    def test_unrecognized_status_is_uncertain(self):
        rows = [row('a', '1234567890abcdef', 'unexpected')]
        self.assertEqual(selected_batch_summary(rows, 'a'),
                         '선택 배치 1234567890ab · 완료 0/1 · 대기 0 · 실행 0 · 실패 0 · 취소 0 · 확인 필요 1')


if __name__ == '__main__':
    unittest.main()
