import copy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from packing_engine import budget, reporting
from packing_engine.evidence import supplement
from packing_engine.verify import compare_bound


class EvidenceTests(unittest.TestCase):
    def test_contracted_start_requires_original_exact_certificate_binding(self):
        from packing_engine.verify import verify_instance
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);folder=root/'catalog/extra_seeds/contracted_circles';folder.mkdir(parents=True)
            instance={'id':'case','family':'circles_in_circle','n':1,'objective':'minimize','radii_mode':'equal','objective_quantity':'container_radius',
                      'benchmark':{'value':'3','source_url':'https://example.org','interval':{'lower':'3','upper':'3'}}}
            frozen=root/'catalog/frozen_instances.jsonl';frozen.write_text(json.dumps(instance)+'\n')
            witness={'family':'circles_in_circle','n':1,'container':{'radius':'2'},'objects':[{'x':'0.5','y':'0','r':'1'}]}
            certificate=verify_instance(witness,instance)
            state={'instance_id':'case','best_points':[[.5,0.]],'best_size':2.000000001}
            entry={'instance_id':'case','prior_certified_objective_exact':'2','origin':'converted certified source'}
            for prefix,value in [('source_witness',witness),('source_certificate',certificate),('seed_state',state)]:
                path=folder/(prefix+'.json');path.write_text(json.dumps(value))
                entry[prefix+'_path']=str(path.relative_to(root));entry[prefix+'_sha256']=hashlib.sha256(path.read_bytes()).hexdigest()
            manifest={'frozen_catalog_sha256':hashlib.sha256(frozen.read_bytes()).hexdigest(),'entries':[entry]}
            target=folder/'manifest.json';target.write_text(json.dumps(manifest))
            revised,_=supplement(root,[instance])
            self.assertEqual(revised[0]['seed_state_origin'],'converted certified source')
            self.assertNotIn('seed_state_path',instance)
            witness['objects'][0]['x']='0.6'
            path=root/entry['source_witness_path'];path.write_text(json.dumps(witness))
            entry['source_witness_sha256']=hashlib.sha256(path.read_bytes()).hexdigest()
            target.write_text(json.dumps(manifest))
            with self.assertRaisesRegex(ValueError,'canonical identity'):supplement(root,[instance])

    def test_additional_maximization_overlay_blocks_stale_claim(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);(root/'catalog').mkdir()
            instance={'id':'variable','objective':'maximize','benchmark':{
                'source_url':'https://example.org/old','interval':{'lower':'5','upper':'6'}}}
            frozen=root/'catalog/frozen_instances.jsonl';frozen.write_text(json.dumps(instance)+'\n')
            overlay={'frozen_catalog_sha256':hashlib.sha256(frozen.read_bytes()).hexdigest(),'instances':[{
                'id':'variable','stronger_public_reports':[{'lower':'7','upper':'8','source':'https://example.org/new'}]}]}
            (root/'catalog/pending_additional_competitors.json').write_text(json.dumps(overlay))
            revised,_=supplement(root,[instance])
            self.assertFalse(compare_bound('6.5',revised[0]['benchmark']['interval'],'maximize')['strictly_better_than_entire_interval'])
            self.assertEqual(revised[0]['benchmark']['interval']['lower'],'7')

    def test_stronger_public_report_blocks_stale_table_improvement(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);(root/'catalog').mkdir()
            instance={'id':'example','n':10,'objective':'minimize','benchmark':{
                'source_url':'https://example.org/old','value':'5.5','interval':{'lower':'5','upper':'6'}}}
            frozen=root/'catalog/frozen_instances.jsonl';frozen.write_text(json.dumps(instance)+'\n')
            (root/'catalog/instances.jsonl').write_text(json.dumps(instance)+'\n')
            overlay={'frozen_catalog_sha256':hashlib.sha256(frozen.read_bytes()).hexdigest(),'instances':[{
                'id':'example','stronger_public_reports':[{'lower':'3.9','upper':'4.1','source':'https://example.org/new'}]}]}
            (root/'catalog/pending_public_competitors.json').write_text(json.dumps(overlay))
            revised,changes=supplement(root,[instance])
            self.assertTrue(compare_bound('4.5',instance['benchmark']['interval'])['strictly_better_than_entire_interval'])
            self.assertFalse(compare_bound('4.5',revised[0]['benchmark']['interval'])['strictly_better_than_entire_interval'])
            self.assertEqual(revised[0]['benchmark']['source_url'],'https://example.org/new')
            self.assertEqual(revised[0]['benchmark']['original_source_url'],'https://example.org/old')
            # The active catalogue may evolve without breaking frozen evidence binding.
            (root/'catalog/instances.jsonl').write_text(json.dumps(revised[0])+'\n')
            repeated,_=supplement(root,revised)
            self.assertEqual(repeated[0]['benchmark']['interval'],revised[0]['benchmark']['interval'])

    def test_job_inputs_are_immutable_across_round_refinements(self):
        with tempfile.TemporaryDirectory() as temp:
            db=budget.initialize(Path(temp)/'queue.db')
            original={'id':'example','family':'circles_in_square','n':1,'benchmark':{'value':'3'}}
            budget.enqueue(db,original,1,5)
            later=copy.deepcopy(original);later['benchmark']['value']='2'
            budget.enqueue(db,later,2,5)
            first=budget.claim(db)
            self.assertEqual(first['instance']['benchmark']['value'],'3')
            budget.settle(db,first['attempt_id'],.1,result={'objective':3})
            second=budget.claim(db)
            self.assertEqual(second['instance']['benchmark']['value'],'2')
            self.assertEqual(reporting.collect(db)[0]['instance']['benchmark']['value'],'3')
            db.close()

    def test_source_checked_refinement_preserves_frozen_input(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);(root/'catalog').mkdir()
            source=root/'catalog/source.html';source.write_text('r = 5/2')
            instance={'id':'example','benchmark':{'source_url':'https://example.org','interval':{'lower':'2.4','upper':'2.6'}}}
            frozen=root/'catalog/instances.jsonl';frozen.write_text(json.dumps(instance)+'\n')
            digest=hashlib.sha256(frozen.read_bytes()).hexdigest()
            override={'frozen_catalog_sha256':digest,'overrides':[{'id':'example','source_url':'https://example.org',
                'source_snapshot':'catalog/source.html','source_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),
                'benchmark_interval':{'lower':'5/2','upper':'5/2'},'exact_expression':'5/2'}]}
            (root/'catalog/exact_bound_overrides.json').write_text(json.dumps(override))
            revised,changes=supplement(root,[instance])
            self.assertEqual(revised[0]['benchmark']['interval']['lower'],'5/2')
            self.assertEqual(instance['benchmark']['interval']['lower'],'2.4')
            self.assertEqual(hashlib.sha256(frozen.read_bytes()).hexdigest(),digest)
            self.assertEqual(len(changes),1)
            source.write_text('changed source')
            with self.assertRaises(ValueError):supplement(root,[instance])


if __name__=='__main__':unittest.main()
