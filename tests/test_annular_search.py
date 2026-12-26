import unittest
import numpy as np
from packing_engine.annular_search_v1 import deform
class AnnularTests(unittest.TestCase):
    def test_radial_norm_and_localization(self):
        rng=np.random.default_rng(9);p=rng.normal(size=(1000,2));p*=rng.uniform(0,19,size=(1000,1))/np.linalg.norm(p,axis=1)[:,None]
        p[0]=0
        for mode in [3,6,9,12]:
            q=deform(p,20,.2,4,mode,.76)
            np.testing.assert_allclose(np.linalg.norm(q,axis=1),np.linalg.norm(p,axis=1),rtol=5e-16,atol=5e-15)
            np.testing.assert_array_equal(q[np.linalg.norm(p,axis=1)<=15],p[np.linalg.norm(p,axis=1)<=15])
            self.assertLessEqual(np.max(np.linalg.norm(q-p,axis=1)),.2+1e-14)
    def test_zero_control_identity(self):
        p=np.array([[0.,0.],[18.,2.],[-19.,0.]])
        for mode in [3,6,9,12]:np.testing.assert_array_equal(deform(p,20,0,6,mode,1.2),p)
    def test_deterministic_and_nonrigid(self):
        theta=np.linspace(0,2*np.pi,100,endpoint=False);p=19*np.column_stack([np.cos(theta),np.sin(theta)])
        a=deform(p,20,.1,6,3,.5);np.testing.assert_array_equal(a,deform(p,20,.1,6,3,.5))
        angles=np.arctan2(a[:,1]*p[:,0]-a[:,0]*p[:,1],(a*p).sum(axis=1))
        self.assertGreater(np.ptp(angles),.005)
if __name__=='__main__':unittest.main()

class AnnularAdapterTests(unittest.TestCase):
    def test_control_uses_same_polish_pipeline_and_restores(self):
        import json,tempfile
        from pathlib import Path
        from unittest.mock import patch
        from packing_engine.annular_search_v1 import run_annular
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'state.json'
            state={'instance_id':'test','best_points':[[-1.,0.],[1.,0.]],'best_size':2.,'witness':{'objects':[{'r':'1'},{'r':'1'}]}}
            path.write_text(json.dumps(state))
            instance={'id':'test','family':'circles_in_circle','n':2,'annular_amplitude':0,'annular_width':4}
            with patch('packing_engine.annular_search_v1._soft_polish',side_effect=lambda p,*a,**k:p.copy()) as soft,patch('packing_engine.annular_search_v1._linear_polish',side_effect=lambda p,r,s,*a,**k:(p.copy(),s)) as linear:
                result=run_annular(instance,19,.09,path)
                self.assertGreater(soft.call_count,0);self.assertEqual(soft.call_count,linear.call_count)
                self.assertTrue(result['coordinates_unchanged']);self.assertEqual(result['objective'],2.)
                old_iteration=result['iteration'];old_rng=result['rng_state'];modes=result['mode_order']
                restored=run_annular(instance,19,.001,path)
                self.assertEqual(restored['iteration'],old_iteration);self.assertEqual(restored['rng_state'],old_rng);self.assertEqual(restored['mode_order'],modes)
