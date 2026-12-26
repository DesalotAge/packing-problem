import json,tempfile,time,unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np
from scipy.optimize._numdiff import approx_derivative
from packing_engine import polygon_continuation_v1 as engine
from packing_engine.search import _polygon_repair,_polygon_witness

class ContinuationGeometryTests(unittest.TestCase):
    def test_active_sat_and_wall_gradient(self):
        poses=np.array([[.17,.13,.21],[.69,.37,-.18]])
        for kind,container,sides,size in [('unit_square','circle',None,1.05),('l_tromino','square',4,2.3),(5,'polygon',3,2.4)]:
            x=np.r_[poses.ravel(),size]
            energy=engine.SoftPolygonEnergy(2,kind,container,sides,3.,.87,13.,time.process_time()+2)
            analytical=energy.evaluate(x)[1]
            numeric=approx_derivative(lambda z:energy.evaluate(z)[0],x,method='3-point').ravel()
            np.testing.assert_allclose(analytical,numeric,atol=2e-7,rtol=2e-6)
    def test_scale_changes_actual_overlap(self):
        x=np.array([0.,0.,0.,.8,0.,0.,3.])
        small=engine.SoftPolygonEnergy(2,'unit_square','square',4,3.,.75,100.,time.process_time()+1)
        full=engine.SoftPolygonEnergy(2,'unit_square','square',4,3.,1.,100.,time.process_time()+1)
        small.evaluate(x);full.evaluate(x)
        self.assertEqual(small.last_terms['pair_penalty_unweighted'],0.)
        self.assertAlmostEqual(full.last_terms['pair_penalty_unweighted'],.04)
    def test_stage_optimizes_and_reduces_energy(self):
        poses=np.array([[-.55,.08,.13],[.55,-.08,-.17]])
        p,L,info=engine.optimize_stage(poses,2.6,'unit_square','square',4,2.6,.8,100.,time.process_time()+.25,maxiter=40)
        self.assertGreater(info['iterations'],0);self.assertGreater(info['evaluations'],1)
        self.assertIsNotNone(info['final_energy']);self.assertLess(info['final_energy'],info['initial_energy'])
        self.assertLess(L,2.6);self.assertGreater(np.linalg.norm(p-poses),.001)
    def test_expired_deadline(self):
        f=engine.SoftPolygonEnergy(1,'unit_square','circle',None,2.,1.,1.,0)
        with self.assertRaises(engine.BudgetExpired):f.evaluate(np.array([0.,0.,0.,2.]))
    def test_nonconvex_components_do_not_fill_missing_corner(self):
        # Bounding boxes overlap, while the two actual L shapes do not.
        f=engine.SoftPolygonEnergy(2,'l_tromino','square',4,8.,1.,100.,time.process_time()+1)
        f.evaluate(np.array([0.,0.,0.,1.1,1.1,0.,8.]))
        self.assertEqual(f.last_terms['pair_penalty_unweighted'],0.)
        f.evaluate(np.array([0.,0.,0.,.8,.8,0.,8.]))
        self.assertGreater(f.last_terms['pair_penalty_unweighted'],0.)

class ContinuationAdapterTests(unittest.TestCase):
    def seed(self):
        instance={'id':'continuation-two','family':'squares_in_square','n':2,'objective':'minimize','objective_quantity':'container_side',
                  'continuation_scales':[.8,1.],'continuation_penalties':[100.,20000.]}
        poses=np.array([[-.55,.08,.13],[.55,-.08,-.17]])
        best,L=_polygon_repair(poses,'unit_square','square',4)
        state={'instance_id':instance['id'],'seed':-1,'best_poses':best.tolist(),'best_size':L,'iteration':0,
               'witness':_polygon_witness(best,'unit_square',L,'square',4,instance)}
        return instance,state
    def test_real_multistage_pipeline_and_exact_output(self):
        instance,state=self.seed();called=[];real=engine.optimize_stage
        def stage(*args,**kwargs):
            called.append(args[6]);return real(*args,**kwargs)
        with tempfile.TemporaryDirectory() as directory,patch.object(engine,'optimize_stage',side_effect=stage):
            path=Path(directory)/'state.json';result=engine.run_continuation(instance,17,.45,path,state)
            self.assertIn(.8,called);self.assertIn(1.,called)
            self.assertGreaterEqual(len(result['continuation_events']),1)
            cert=engine.verify_output(result,instance);self.assertTrue(cert['valid'],cert['errors'])
            self.assertLessEqual(result['objective'],state['best_size'])
            for o in result['witness']['objects']:self.assertNotIn('scale',o)
    def test_resume_keeps_pending_stage_rng_and_incumbent(self):
        instance,state=self.seed()
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'state.json'
            first=engine.run_continuation(instance,17,.001,path,state)
            first['pending_continuation']={'iteration':0,'stage_index':1,'poses':first['best_poses'],'size':first['best_size'],'reference':first['best_size'],'stages':[],'completed_scale_one':False}
            path.write_text(json.dumps(first));saved_rng=first['rng_state']
            second=engine.run_continuation(instance,17,.001,path)
            self.assertEqual(second['rng_state'],saved_rng);self.assertEqual(second['pending_continuation']['stage_index'],1)
            self.assertEqual(second['best_poses'],first['best_poses'])
            # A new seed must not inherit partly softened geometry as an incumbent.
            third=engine.run_continuation(instance,19,.001,path)
            self.assertIsNone(third['pending_continuation']);self.assertEqual(third['best_poses'],first['best_poses'])
    def test_unit_scale_control_and_no_source_mutation(self):
        instance,state=self.seed();instance['continuation_scales']=[1.,1.];before=json.dumps(state,sort_keys=True)
        with tempfile.TemporaryDirectory() as directory:
            result=engine.run_continuation(instance,22,.001,Path(directory)/'state.json',state)
            self.assertEqual(result['continuation_configuration']['scales'],[1.,1.]);self.assertEqual(json.dumps(state,sort_keys=True),before)
    def test_rejects_incomplete_scale_schedule(self):
        instance,state=self.seed();instance['continuation_scales']=[.8,.9]
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(ValueError):engine.run_continuation(instance,1,.01,Path(directory)/'state.json',state)
if __name__=='__main__':unittest.main()
