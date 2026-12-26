"""Mocked resume and immutable-input audit: no numerical worker is launched."""
import copy
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from packing_engine import budget, campaign, evidence, reporting


class ResumeAuditTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        for name in ('catalog','results','reports'):(self.root/name).mkdir()
        self.old_cwd=Path.cwd()
        self.db=budget.initialize(self.root/'results/queue.sqlite3')
        (self.root/'results/infrastructure_gate.json').write_text('{"passed":true}')

    def tearDown(self):
        os.chdir(self.old_cwd);self.db.close();self.temp.cleanup()

    def instance(self,ident='fixed',bound='5'):
        return {'id':ident,'n':2,'family':'circles_in_circle','group':'A','radii_mode':'equal',
                'objective':'minimize','objective_quantity':'container_radius',
                'benchmark':{'value':bound,'interval':{'lower':bound,'upper':bound},'source_url':'https://example.invalid/audit'}}

    def write_catalog(self,items):
        text=''.join(json.dumps(x)+'\n' for x in items)
        (self.root/'catalog/instances.jsonl').write_text(text)
        (self.root/'catalog/frozen_instances.jsonl').write_text(text)

    def run_mocked_resume(self,round_number):
        for r in range(1,round_number):
            (self.root/f'reports/round_{r}.json').write_text('{"completed":true}')
        (self.root/f'reports/round_{round_number}.json').write_text(json.dumps({'completed':False,'decision':{'original_plan':'keep-me'}}))
        before=[dict(r) for r in self.db.execute('SELECT * FROM jobs ORDER BY id')]
        def stop_without_workers(*args,**kwargs):
            (self.root/'results/STOP').write_text('mocked test stop')
        with patch('packing_engine.search.supported',return_value=True), \
             patch.object(reporting,'promote',side_effect=AssertionError('promotion recomputed during committed resume')), \
             patch.object(evidence,'supplement',side_effect=AssertionError('evidence recomputed during committed resume')), \
             patch.object(budget,'enqueue',side_effect=AssertionError('resume attempted to add or inflate jobs')), \
             patch.object(budget,'enqueue_many',side_effect=AssertionError('resume attempted to add a new round plan')), \
             patch.object(campaign.scheduler,'run',side_effect=stop_without_workers) as runner, \
             patch.object(reporting,'export',return_value=[]):
            campaign.run(self.root,workers=13)
        runner.assert_called_once()
        after=[dict(r) for r in self.db.execute('SELECT * FROM jobs ORDER BY id')]
        self.assertEqual(before,after)
        marker=json.loads((self.root/f'reports/round_{round_number}.json').read_text())
        self.assertEqual(marker['decision'],{'original_plan':'keep-me'})
        return marker

    def test_round_two_resume_retains_committed_inputs_and_allocation(self):
        old=self.instance();budget.enqueue(self.db,old,2,17)
        # The mutable current catalog and instance lookup now disagree with the
        # already committed job, as they can after new evidence arrives.
        revised=self.instance(bound='3')
        budget.enqueue(self.db,revised,2,999)
        self.write_catalog([revised,self.instance('uncommitted')])
        marker=self.run_mocked_resume(2)
        self.assertEqual(marker['cpu_allocation_per_instance'],17)
        self.assertEqual(marker['replicas'],1)
        job=budget.claim(self.db)
        self.assertEqual(job['instance']['benchmark']['value'],'5')
        self.assertEqual(job['allocation'],17)

    def test_round_four_resume_does_not_adopt_new_worker_replica_count(self):
        instance=self.instance();self.write_catalog([instance])
        budget.enqueue(self.db,instance,4,9,replica=0)
        budget.enqueue(self.db,instance,4,11,replica=1)
        marker=self.run_mocked_resume(4)
        self.assertEqual(marker['cpu_allocation_per_instance'],20)
        self.assertEqual(marker['replicas'],2)
        self.assertEqual(self.db.execute('SELECT count(*) FROM jobs').fetchone()[0],2)

    def test_interrupted_migration_backfills_null_snapshots_before_new_evidence(self):
        instance=self.instance();budget.enqueue(self.db,instance,1,5)
        # Emulate a crash after ADD COLUMN but before snapshot backfill. The
        # column is present, but the old committed row has a NULL snapshot.
        self.db.execute('UPDATE jobs SET instance_payload=NULL')
        migrated=budget.initialize(self.root/'results/queue.sqlite3');migrated.close()
        budget.enqueue(self.db,self.instance(bound='3'),2,5)
        first=budget.claim(self.db)
        self.assertEqual(first['instance']['benchmark']['value'],'5')

    def test_legacy_schema_migration_preserves_input_at_migration(self):
        path=self.root/'results/legacy.sqlite3'
        db=sqlite3.connect(path)
        db.executescript('''CREATE TABLE instances(id TEXT PRIMARY KEY,payload TEXT NOT NULL);
        CREATE TABLE jobs(id TEXT PRIMARY KEY,instance_id TEXT NOT NULL,round INTEGER NOT NULL,
        seed INTEGER NOT NULL,allocation REAL NOT NULL,pool TEXT NOT NULL,status TEXT NOT NULL DEFAULT 'queued',
        kind TEXT NOT NULL DEFAULT 'search',retries INTEGER NOT NULL DEFAULT 0,created REAL NOT NULL);''')
        db.execute('INSERT INTO instances VALUES (?,?)',('fixed',json.dumps(self.instance())))
        db.execute("INSERT INTO jobs VALUES ('legacy','fixed',1,7,5,'search','queued','search',0,1)")
        db.commit();db.close()
        upgraded=budget.initialize(path)
        budget.enqueue(upgraded,self.instance(bound='3'),2,5)
        self.assertEqual(budget.claim(upgraded)['instance']['benchmark']['value'],'5')
        upgraded.close()

    def test_competing_bound_combination_remains_exact(self):
        instance=self.instance(bound='5');self.write_catalog([instance])
        frozen=self.root/'catalog/frozen_instances.jsonl'
        low='4999999999999999999999999999999999999999/1000000000000000000000000000000000000000'
        overlay={'frozen_catalog_sha256':hashlib.sha256(frozen.read_bytes()).hexdigest(),
                 'instances':[{'id':'fixed','stronger_public_reports':[{'lower':low,'upper':'5','source':'https://example.invalid/new'}]}]}
        (self.root/'catalog/pending_public_competitors.json').write_text(json.dumps(overlay))
        revised,_=evidence.supplement(self.root,[instance])
        self.assertEqual(revised[0]['benchmark']['interval']['lower'],low)
        self.assertEqual(revised[0]['benchmark']['interval']['upper'],'5')
        self.assertNotIn('category',revised[0]);self.assertNotIn('novelty_verified',revised[0])
        self.assertEqual(instance['benchmark']['interval']['lower'],'5')


if __name__=='__main__':unittest.main()
