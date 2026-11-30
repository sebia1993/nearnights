import unittest

from studio.local_ai.reconciliation import collect_matches


class QueueIdentityTests(unittest.TestCase):
    def setUp(self):
        self.job = {'prompt_id': 'own'}
        self.own = [0, 'own', 'expected']
        self.record = {'prompt': self.own, 'status': {'completed': True}}

    def match(self, entry, job):
        if isinstance(entry, (list, tuple)) and len(entry) == 3 and entry[2] == 'expected':
            if job['prompt_id'] in (None, entry[1]):
                return entry[1]
        return None

    def collect(self, pending=(), running=(), history=None):
        return collect_matches({'queue_pending': pending, 'queue_running': running},
                               history or {}, self.job, self.match)

    def test_unidentifiable_pending_entry_blocks_delete(self):
        for malformed in (None, {}, [], [0], [0, None], [0, '']):
            with self.subTest(malformed=malformed):
                self.assertIsNone(self.collect(pending=[self.own, malformed]))

    def test_unidentifiable_running_entry_blocks_terminal_adoption(self):
        self.assertIsNone(self.collect(running=[[0, None]], history={'own': self.record}))

    def test_unidentifiable_entry_blocks_unknown_binding(self):
        self.job['prompt_id'] = None
        self.assertIsNone(self.collect(pending=[self.own], running=[{}]))

    def test_distinct_identifiable_foreign_entry_remains_allowed(self):
        self.assertEqual(self.collect(pending=[self.own], running=[[0, 'foreign', 'other']]),
                         {'own': ('pending', None)})

    def test_corrected_snapshot_recovers(self):
        self.assertIsNone(self.collect(pending=[self.own, None]))
        self.assertEqual(self.collect(pending=[self.own]), {'own': ('pending', None)})
