"""Phase-one gates: transactional claims, concurrent workers and crash safety."""
import json
import multiprocessing as mp
import sqlite3
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from packing_engine import budget, scheduler


def _claim_once(db_path):
    db = budget.connect(db_path)
    try:
        return budget.claim(db)
    finally:
        db.close()


class SchedulerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.path = self.root / 'queue.sqlite3'
        self.db = budget.initialize(self.path, search_limit=120, certification_limit=10, admin_limit=60)

    def tearDown(self):
        self.db.close()
        self.temp.cleanup()

    def instance(self, name):
        return {'id': name, 'family': 'test', 'n': 1}

    def test_atomic_claims_and_deterministic_ids(self):
        ids = set()
        for i in range(12):
            args = (self.db, self.instance(f'atomic-{i}'), 1, 5)
            first = budget.enqueue(*args, kind='test_work')
            self.assertEqual(first, budget.enqueue(*args, kind='test_work'))
            ids.add(first)
        with ThreadPoolExecutor(max_workers=8) as pool:
            claims = list(pool.map(_claim_once, [self.path] * 16))
        claimed = [c for c in claims if c]
        self.assertEqual(len(claimed), 12)
        self.assertEqual({c['id'] for c in claimed}, ids)
        self.assertEqual(len({c['attempt_id'] for c in claimed}), 12)
        self.assertEqual(self.db.execute("SELECT reserved FROM pools WHERE name='search'").fetchone()[0], 60)

    def test_round_plan_is_all_or_nothing_on_mid_batch_failure(self):
        self.db.execute("CREATE TRIGGER reject_tail BEFORE INSERT ON jobs WHEN NEW.instance_id='bad' BEGIN SELECT RAISE(ABORT,'injected failure'); END")
        plan=[{'instance':self.instance(name),'round_number':2,'allocation':5} for name in ('good','bad')]
        with self.assertRaises(sqlite3.IntegrityError):budget.enqueue_many(self.db,plan)
        self.assertEqual(self.db.execute('SELECT count(*) FROM jobs').fetchone()[0],0)
        self.assertEqual(self.db.execute('SELECT count(*) FROM instances').fetchone()[0],0)
        self.db.execute('DROP TRIGGER reject_tail')
        ids=budget.enqueue_many(self.db,plan)
        self.assertEqual(ids,budget.enqueue_many(self.db,plan))
        self.assertEqual(self.db.execute('SELECT count(*) FROM jobs').fetchone()[0],2)

    def test_two_cpu_workers_and_aggregate_accounting(self):
        for i in range(2):
            budget.enqueue(self.db, self.instance(f'parallel-{i}'), 1, 5, kind='test_work')
        scheduler.run(self.path, self.root, workers=2,poll_seconds=.1)
        attempts = self.db.execute('SELECT * FROM attempts ORDER BY started').fetchall()
        self.assertEqual(len(attempts), 2)
        self.assertTrue(all(a['status'] == 'completed' for a in attempts))
        results = [json.loads(a['result']) for a in attempts]
        self.assertEqual(len({r['pid'] for r in results}), 2)
        # Both jobs were alive concurrently according to controller timestamps.
        self.assertLess(max(a['started'] for a in attempts), min(a['finished'] for a in attempts))
        charged = sum(a['charged_cpu'] for a in attempts)
        event = json.loads(self.db.execute("SELECT payload FROM events WHERE type='controller_cpu'").fetchone()[0])
        self.assertGreaterEqual(charged, event['reaped_worker_cpu'])
        self.assertGreater(event['reaped_worker_cpu'], .5)
        self.assertEqual(self.db.execute("SELECT reserved FROM pools WHERE name='search'").fetchone()[0], 0)

    def test_checkpoint_restoration_between_rounds(self):
        instance = self.instance('resume')
        for round_number in (1, 2):
            budget.enqueue(self.db, instance, round_number, 5, kind='test_work')
            scheduler.run(self.path, self.root, workers=1,poll_seconds=.1)
        checkpoint = json.loads((self.root / 'results/checkpoints/resume.json').read_text())
        self.assertEqual(checkpoint['iterations'], 2)
        results = [json.loads(a['result']) for a in self.db.execute('SELECT result FROM attempts ORDER BY started')]
        self.assertEqual([r['restored_iterations'] for r in results], [1, 2])

    def test_failed_attempt_charged_and_checkpoint_survives(self):
        budget.enqueue(self.db, self.instance('crash'), 1, 5, kind='test_crash')
        scheduler.run(self.path, self.root, workers=1,poll_seconds=.1)
        a = self.db.execute('SELECT * FROM attempts').fetchone()
        self.assertEqual(a['status'], 'failed')
        self.assertEqual(a['charged_cpu'], a['reservation'])
        self.assertTrue((self.root / 'results/checkpoints/crash.json').exists())

    def test_abandoned_attempt_recovery_charges_full_and_retries(self):
        budget.enqueue(self.db, self.instance('abandoned'), 1, 5, kind='test_work')
        job = budget.claim(self.db)
        checkpoint = self.root / 'results/checkpoints/abandoned.json'
        scheduler.atomic_json(checkpoint, {'iterations': 41})
        budget.heartbeat(self.db, job['attempt_id'], .2)
        # An interrupted controller's claimed attempt has no live process here.
        scheduler.run(self.path, self.root, workers=1,poll_seconds=.1)
        attempts = self.db.execute('SELECT * FROM attempts ORDER BY started').fetchall()
        self.assertEqual(len(attempts), 2)
        self.assertEqual(attempts[0]['status'], 'failed')
        self.assertEqual(attempts[0]['charged_cpu'], 5)
        self.assertEqual(attempts[1]['status'], 'completed')
        self.assertEqual(json.loads(attempts[1]['result'])['restored_iterations'], 42)
        self.assertEqual(self.db.execute('SELECT retries FROM jobs').fetchone()[0], 1)

    def test_no_claim_can_overdraw_pool(self):
        for i in range(3):
            budget.enqueue(self.db, self.instance(f'limit-{i}'), 1, 50, kind='test_work')
        self.assertIsNotNone(budget.claim(self.db))
        self.assertIsNotNone(budget.claim(self.db))
        self.assertIsNone(budget.claim(self.db))
        pool = self.db.execute("SELECT * FROM pools WHERE name='search'").fetchone()
        self.assertLessEqual(pool['charged'] + pool['reserved'], pool['limit_cpu'])


if __name__ == '__main__':
    unittest.main()
