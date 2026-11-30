import unittest

from studio.local_ai.reconciliation import collect_matches


class ReconciliationTests(unittest.TestCase):
    def setUp(self):
        self.job = {'prompt_id': 'own'}
        self.own = [0, 'own', 'expected']
        self.foreign = [0, 'own', 'other']
        self.record = {'prompt': self.own, 'status': {'completed': True}}

    @staticmethod
    def match(entry, job):
        if isinstance(entry, list) and len(entry) == 3 and entry[2] == 'expected':
            if job['prompt_id'] in (None, entry[1]):
                return entry[1]
        return None

    def collect(self, pending=(), running=(), history=None):
        return collect_matches({'queue_pending': pending, 'queue_running': running},
                               history or {}, self.job, self.match)

    def test_normal_queue_to_history_overlap(self):
        self.assertEqual(self.collect(running=[self.own], history={'own': self.record}),
                         {'own': ('history', self.record)})

    def test_duplicate_queue_entries_rejected(self):
        self.assertIsNone(self.collect(pending=[self.own, self.own]))
        self.assertIsNone(self.collect(pending=[self.own], running=[self.own]))

    def test_conflicting_identity_for_known_prompt_rejected(self):
        self.assertIsNone(self.collect(pending=[self.own, self.foreign]))
        self.assertIsNone(self.collect(pending=[self.foreign], history={'own': self.record}))
        self.assertIsNone(self.collect(pending=[self.own], history={'own': {'prompt': self.foreign}}))

    def test_unknown_prompt_conflict_rejected(self):
        self.job['prompt_id'] = None
        self.assertIsNone(self.collect(pending=[self.own, self.foreign]))
        self.assertIsNone(self.collect(pending=[self.foreign], history={'own': self.record}))

    def test_distinct_foreign_prompt_ignored(self):
        self.assertEqual(self.collect(pending=[self.own, [0, 'foreign', 'other']]),
                         {'own': ('pending', None)})

    def test_mismatched_history_key_rejected(self):
        self.assertIsNone(self.collect(history={'other': self.record}))

    def test_two_matching_prompt_ids_remain_ambiguous(self):
        self.job['prompt_id'] = None
        self.assertEqual(len(self.collect(pending=[self.own, [0, 'second', 'expected']])), 2)
