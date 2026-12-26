"""Independent audit gates for promotion, comparison and result classification."""
import csv
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from packing_engine import budget, campaign, reporting
from packing_engine.scheduler import atomic_json
from packing_engine.verify import verify_instance


class CampaignAuditTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name)
        (self.root/'results').mkdir()
        (self.root/'reports').mkdir()
        self.db=budget.initialize(self.root/'results/queue.sqlite3',search_limit=1000,certification_limit=1000,admin_limit=100)

    def tearDown(self):
        self.db.close();self.temp.cleanup()

    def instance(self,ident='audit',sense='minimize',interval=('2','2.1')):
        # Avoid the random deterministic ordinary-result certification sample.
        while int(hashlib.sha256(ident.encode()).hexdigest()[:8],16)%40==0:ident+='x'
        return {'id':ident,'family':'circles_in_circle','n':1,'group':'A',
                'radii_mode':'equal','objective':sense,'objective_quantity':'container_radius',
                'benchmark':{'value':'2.05','interval':{'lower':interval[0],'upper':interval[1]},'source_url':'https://example.invalid/test-only'}}

    def witness(self,radius):
        return {'family':'circles_in_circle','n':1,'container':{'radius':str(radius)},
                'objects':[{'x':'0','y':'0','r':'1'}]}

    def add(self,instance,value,round_number=1,**extra):
        budget.enqueue(self.db,instance,round_number,10)
        job=budget.claim(self.db)
        self.assertIsNotNone(job)
        result={'objective':value,'witness':self.witness(value),'contact_signature':{'edges':0,'degree_histogram':[1]},**extra}
        budget.settle(self.db,job['attempt_id'],2,result=result)
        return job,result

    def queued_certifications(self):
        return self.db.execute("SELECT count(*) FROM jobs WHERE kind='certify'").fetchone()[0]

    def test_supplementary_results_export_without_retroactive_promotion(self):
        instance=self.instance('supplementary-audit')
        budget.enqueue(self.db,instance,1,10,kind='supplementary_search')
        job=budget.claim(self.db)
        budget.settle(self.db,job['attempt_id'],1,result={'objective':1.9,'witness':self.witness(1.9),'contact_signature':{}})
        self.assertEqual(reporting.ranked(self.db,1),[])
        self.assertEqual(reporting.promote(self.db,1,1)[0],[])
        reporting.export(self.db,self.root,'test supplementary export')
        with (self.root/'results/leaderboard.csv').open() as stream:
            rows=list(csv.DictReader(stream))
        self.assertEqual([r['instance_id'] for r in rows],[instance['id']])

    def test_strict_comparison_key_queues_real_numerical_improvement(self):
        job,result=self.add(self.instance(),1.9)
        campaign.completed(self.db,job,result,self.root)
        self.assertEqual(self.queued_certifications(),1)

    def test_inside_or_equal_to_source_interval_is_not_improvement(self):
        for index,value in enumerate((2.0,2.02,2.05,2.1)):
            job,result=self.add(self.instance(f'interval-{index}'),value)
            campaign.completed(self.db,job,result,self.root)
        self.assertEqual(self.queued_certifications(),0)

    def test_maximization_uses_upper_interval_endpoint(self):
        for index,value in enumerate((2.05,2.1,2.11)):
            instance=self.instance(f'maximum-{index}',sense='maximize')
            job,result=self.add(instance,value)
            campaign.completed(self.db,job,result,self.root)
        self.assertEqual(self.queued_certifications(),1)

    def test_exact_admissibility_is_never_automatic_novelty(self):
        instance=self.instance();witness=self.witness('1.9')
        folder=self.root/'results/certified/example';folder.mkdir(parents=True)
        atomic_json(folder/'witness.json',witness)
        job={'kind':'certify','id':'cert-test','instance':{'canonical_instance':instance,'witness_path':str(folder/'witness.json')}}
        certificate=verify_instance(witness,instance)
        self.assertTrue(certificate['valid'])
        campaign.completed(self.db,job,certificate,self.root)
        assessment=json.loads((folder/'assessment.json').read_text())
        self.assertEqual(assessment['category'],'B')
        self.assertFalse(assessment['novelty_verified'])
        self.assertTrue(assessment['comparison']['strictly_better_than_entire_interval'])
        self.assertTrue(assessment['valid'])

    def test_failed_canonical_binding_never_certified(self):
        instance=self.instance();witness=self.witness('1.9')
        witness['object_radius']='1/2';witness['objects'][0]['r']='1/2'
        folder=self.root/'results/certified/wrong-dimensions';folder.mkdir(parents=True)
        atomic_json(folder/'witness.json',witness)
        job={'kind':'certify','id':'cert-bad','instance':{'canonical_instance':instance,'witness_path':str(folder/'witness.json')}}
        campaign.completed(self.db,job,verify_instance(witness,instance),self.root)
        assessment=json.loads((folder/'assessment.json').read_text())
        self.assertFalse(assessment['valid'])
        self.assertNotIn(assessment['category'],('A','C'))

    def test_round_gain_uses_current_round_baseline(self):
        self.add(self.instance(),2.05,round_number=2,
                 round_start_objective=2.1,history=[{'objective':100},{'objective':2.05}])
        self.assertAlmostEqual(reporting.ranked(self.db,2)[0]['gain_per_cpu'],.025)

    def test_missing_round_baseline_does_not_credit_old_history(self):
        self.add(self.instance(),2.05,round_number=2,history=[{'objective':100},{'objective':2.05}])
        self.assertEqual(reporting.ranked(self.db,2)[0]['gain_per_cpu'],0)

    def test_dict_contact_signatures_are_promotable(self):
        for i in range(3):
            self.add(self.instance(f'signature-{i}'),2.01+i*.001,round_start_objective=2.04)
        selected,decision=reporting.promote(self.db,1,3)
        self.assertEqual(len(selected),3)
        self.assertEqual(len({r['instance_id'] for r in selected}),3)

    def test_stagnant_methods_get_only_exploration_slots(self):
        for i in range(12):
            self.add(self.instance(f'stagnant-{i}',interval=('2','2')),2.01,round_number=2,round_start_objective=2.01)
        selected,decision=reporting.promote(self.db,2,10)
        self.assertLessEqual(len(selected),1)

    def test_stagnant_interval_interior_is_not_progress_evidence(self):
        for i in range(12):
            self.add(self.instance(f'uncertain-{i}',interval=('2','3')),2.1,round_number=2,round_start_objective=2.1)
        selected,decision=reporting.promote(self.db,2,10)
        self.assertLessEqual(len(selected),1)

    def test_old_record_without_new_progress_gets_only_exploration(self):
        for i in range(12):
            self.add(self.instance(f'old-record-{i}',interval=('2','2')),1.99,
                     round_number=2,round_start_objective=1.99)
        selected,decision=reporting.promote(self.db,2,10)
        self.assertLessEqual(len(selected),1)

    def test_current_source_comparison_does_not_rewrite_attempt_inputs(self):
        instance=self.instance('revised',interval=('2','2'))
        self.add(instance,1.99)
        revised=json.loads(json.dumps(instance))
        revised['benchmark']['interval']={'lower':'1.98','upper':'1.98'}
        row=reporting.ranked(self.db,instance_overrides={instance['id']:revised})[0]
        self.assertFalse(row['strict_candidate'])
        self.assertGreater(row['relative_gap'],0)
        self.assertEqual(row['attempt']['instance']['benchmark']['interval']['lower'],'2')

    def test_failed_attempt_does_not_count_as_successful_promotion(self):
        job,result=self.add(self.instance(),1.9)
        self.db.execute("UPDATE attempts SET status='failed',error='solver failed' WHERE id=?",(job['attempt_id'],))
        self.assertEqual(reporting.ranked(self.db),[])

    def test_interval_interior_not_exported_as_category_b(self):
        self.add(self.instance(),2.02)
        reporting.export(self.db,self.root)
        with (self.root/'results/leaderboard.csv').open() as f:row=next(csv.DictReader(f))
        self.assertEqual(row['category'],'D')
        self.assertEqual(row['certified'],'False')

    def test_old_certificate_cannot_certify_new_witness(self):
        instance=self.instance();old=self.witness('2.2')
        folder=self.root/'results/certified/old-result';folder.mkdir(parents=True)
        atomic_json(folder/'witness.json',old)
        old_certificate=verify_instance(old,instance)
        campaign.completed(self.db,{'kind':'certify','id':'old-cert','instance':{'canonical_instance':instance,'witness_path':str(folder/'witness.json')}},old_certificate,self.root)
        self.add(instance,2.0)
        reporting.export(self.db,self.root)
        with (self.root/'results/leaderboard.csv').open() as f:row=next(csv.DictReader(f))
        self.assertEqual(row['certified'],'False')


if __name__=='__main__':unittest.main()
