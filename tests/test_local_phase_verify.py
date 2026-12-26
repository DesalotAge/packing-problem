import copy,json,tempfile,unittest
from pathlib import Path
from packing_engine.local_phase_verify import (canonical_sha,certify_start,verify_case,
    compare_radii,read_reference,verify_request)
import hashlib


class LocalPhaseVerificationTests(unittest.TestCase):
    def setUp(self):
        self.instance={'id':'cci-2','n':2,'family':'circles_in_circle','radii_mode':'equal',
                       'objective':'minimize','objective_quantity':'container_radius'}

    def witness(self,radius='2'):
        return {'family':'circles_in_circle','n':2,'container':{'radius':radius},
                'objects':[{'x':'-1','y':'0','r':'1'},{'x':'1','y':'0','r':'1'}]}

    def evaluate(self,source='2',start='2.1',final='2',**kwargs):
        s,t,w=map(self.witness,(source,start,final));sc=certify_start(self.instance,s);tc=certify_start(self.instance,t)
        return verify_case(self.instance,w,s,sc['primary'],t,tc,
                           expected_actual_start_sha256=canonical_sha(t),**kwargs)

    def test_tangency_and_conversion_recovery_not_gain(self):
        result=self.evaluate();self.assertTrue(result['valid']);self.assertTrue(result['comparison']['recovery_only'])
        self.assertFalse(result['verified_algorithm_gain']);self.assertEqual(result['comparison']['gain_vs_source_exact'],'0')
        self.assertEqual(result['independent_integer']['pair_checks'],1)

    def test_strict_gain_beyond_both_sources(self):
        result=self.evaluate(source='3',start='3.1',final='2')
        self.assertTrue(result['verified_algorithm_gain']);self.assertEqual(result['comparison']['gain_vs_best_start_exact'],'1')
        self.assertFalse(result['source_and_start_geometry_recomputed'])

    def test_improved_conversion_does_not_credit_recovery(self):
        result=compare_radii('3','2.5','2.75')
        self.assertTrue(result['beats_source']);self.assertFalse(result['genuine_local_gain'])
        self.assertEqual(result['gain_vs_best_start_exact'],'-1/4')

    def test_tiny_overlap_rejected_by_both_unchanged_checkers(self):
        w=self.witness();w['objects'][1]['x']='0.999999999999999999999999999999'
        result=certify_start(self.instance,w)
        self.assertFalse(result['valid']);self.assertFalse(result['primary']['valid']);self.assertFalse(result['independent_integer']['valid'])

    def test_tiny_escape_and_wrong_radius_rejected(self):
        for field,value in [('x','1.000000000000000000000000000001'),('r','1.000000000000000000000000000001')]:
            w=self.witness();w['objects'][1][field]=value
            self.assertFalse(certify_start(self.instance,w)['valid'])

    def test_stale_existing_certificate_hash_rejected(self):
        w=self.witness();proof=certify_start(self.instance,w);bad=copy.deepcopy(w);bad['container']['radius']='2.1'
        with self.assertRaisesRegex(ValueError,'canonical hash mismatch'):
            verify_case(self.instance,w,bad,proof['primary'],w,proof,expected_actual_start_sha256=canonical_sha(w))

    def test_missing_start_integer_and_actual_start_mismatch(self):
        w=self.witness();proof=certify_start(self.instance,w)
        with self.assertRaisesRegex(ValueError,'independent integer proof'):
            verify_case(self.instance,w,w,proof['primary'],w,proof['primary'])
        with self.assertRaisesRegex(ValueError,'Actual worker start'):
            verify_case(self.instance,w,w,proof['primary'],w,proof,expected_actual_start_sha256='wrong')

    def test_missing_actual_start_is_not_eligible_for_scoring(self):
        w=self.witness();proof=certify_start(self.instance,w)
        result=verify_case(self.instance,w,w,proof['primary'],w,proof)
        self.assertTrue(result['valid']);self.assertFalse(result['algorithm_scoring_eligible'])

    def test_changed_canonical_instance_rejected(self):
        w=self.witness();proof=certify_start(self.instance,w);changed={**self.instance,'normalization':'new metadata'}
        with self.assertRaisesRegex(ValueError,'instance hash mismatch'):
            verify_case(changed,w,w,proof['primary'],w,proof)

    def test_raw_file_hash_is_not_canonical_hash(self):
        w=self.witness()
        with tempfile.TemporaryDirectory() as directory:
            p=Path(directory)/'w.json';p.write_text(json.dumps(w,indent=4)+'\n');raw=hashlib.sha256(p.read_bytes()).hexdigest()
            self.assertNotEqual(raw,canonical_sha(w))
            ref={'path':'w.json','file_sha256':raw,'canonical_sha256':canonical_sha(w)}
            self.assertEqual(read_reference(ref,directory),w)
            with self.assertRaisesRegex(ValueError,'file-byte'):
                read_reference({**ref,'file_sha256':canonical_sha(w)},directory)

    def test_hash_bound_worker_request_roundtrip(self):
        source=self.witness('3');start=self.witness('3.1');final=self.witness('2')
        data={'instance':self.instance,'candidate_witness':final,'source_witness':source,
              'source_certificate':certify_start(self.instance,source)['primary'],
              'converted_start_witness':start,'converted_start_certificate':certify_start(self.instance,start)}
        with tempfile.TemporaryDirectory() as directory:
            request={'mode':'verify_case','expected_actual_start_sha256':canonical_sha(start)}
            for key,value in data.items():
                p=Path(directory)/(key+'.json');p.write_text(json.dumps(value,indent=2)+'\n')
                request[key]={'path':p.name,'file_sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'canonical_sha256':canonical_sha(value)}
            p=Path(directory)/'request.json';p.write_text(json.dumps(request))
            result=verify_request(p)
            self.assertTrue(result['valid']);self.assertTrue(result['verified_algorithm_gain'])


if __name__=='__main__':unittest.main()
