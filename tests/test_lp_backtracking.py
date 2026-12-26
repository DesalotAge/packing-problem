import time,unittest
from unittest.mock import patch
import numpy as np
from packing_engine import search
from packing_engine.lp_backtracking_v1 import select_interpolant,run_backtracking
class BacktrackingTests(unittest.TestCase):
    def test_tangent_step_rejected_but_shorter_feasible(self):
        p=np.array([[1.,0.]]);proposal=p+np.array([[-.001,.1]])
        # Tangent containment permits radius 1.999, but norm curvature defeats it.
        self.assertLessEqual(proposal[0,0]+1,1.999)
        q,L,event=select_interpolant(p,proposal,np.ones(1),2.,'circles_in_circle',time.process_time()+1)
        self.assertGreater(event['full_repaired_size'],2.)
        self.assertLess(L,2.);self.assertGreater(event['selected_alpha'],0);self.assertLess(event['selected_alpha'],1)
        self.assertEqual(len(event['interpolants']),13)
    def test_deadline_does_no_work(self):
        p=np.array([[1.,0.]])
        q,L,e=select_interpolant(p,p,np.ones(1),2.,'circles_in_circle',0)
        self.assertEqual(e['interpolants'],[]);np.testing.assert_array_equal(q,p)
    def test_wrapper_restored_on_exception(self):
        old=search._linear_polish
        with patch.object(search,'run_search',side_effect=RuntimeError('injected')):
            with self.assertRaises(RuntimeError):run_backtracking({},7,.1,'/tmp/nonexistent-backtracking-test.json')
        self.assertIs(search._linear_polish,old)
if __name__=='__main__':unittest.main()
