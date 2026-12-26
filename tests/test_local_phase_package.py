"""Packaging-only tests: no search, geometry checker, or artifact generation."""
import ast,hashlib,json,unittest
from packing_engine.local_phase_package import reconstruct_start,REPLAY,CHECK,REQUIRED
class PackageTests(unittest.TestCase):
    def test_launch_checkpoint_exact_bytes_and_no_input_mutation(self):
        state={'instance_id':'cci-2','seed':-1,'iteration':0,'best_points':[[1.,0.],[-1.,0.]],'witness':{'n':2}}
        expected=dict(state,instance_id='tuning-cci-2-baseline-r0')
        raw=(json.dumps(expected,indent=2,sort_keys=True)+'\n').encode()
        job={'payload':{'id':expected['instance_id']},'initial_checkpoint_sha256':hashlib.sha256(raw).hexdigest()}
        self.assertEqual(reconstruct_start(state,job),raw);self.assertEqual(state['instance_id'],'cci-2')
        job['initial_checkpoint_sha256']='0'*64
        with self.assertRaises(ValueError):reconstruct_start(state,job)
    def test_portable_wrappers_parse_without_running(self):
        for source in (REPLAY,CHECK):ast.parse(source)
        self.assertIn("BASE/'code'",REPLAY);self.assertIn("BASE/'code'",CHECK)
        self.assertIn("BASE/'inputs/converted_start.json'",REPLAY)
        self.assertNotIn('/Users/',REPLAY+CHECK)
        self.assertIn('geometry.py',REQUIRED)
    def test_replay_has_distinct_candidate_and_proof_guard(self):
        self.assertIn("'geometry_verified':False",REPLAY)
        self.assertIn("'saved_certificate_applies':False",REPLAY)
        self.assertIn("expected_actual_start_sha256=None if a.witness",CHECK)
        self.assertIn('if not a.verify:',CHECK)
        self.assertIn('if a.preflight_only:',REPLAY)
