"""Focused wrapper tests use solver doubles; no packing optimization is run."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import numpy as np
from packing_engine import search
from packing_engine import local_solver_v2 as module


class LocalSolverTests(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/'checkpoint.json'
        self.instance={'id':'synthetic','family':'circles_in_circle','n':1,'radii_mode':'equal'}
        self.points=np.array([[2.,0.]]);self.radii=np.ones(1)
        self.soft_requests=[]
        self.lp=SimpleNamespace(x=np.array([-.1,0.,-.1]),fun=-.1,status=0,success=True,message='ok',nit=3)
        self.lbfgs=SimpleNamespace(x=np.array([1.8,0.]),fun=1e-12,status=0,success=True,message='converged',nit=7,nfev=9,njev=9,jac=np.array([1e-9,0.]))

    def fake_linear(self,points,radii,size,family,deadline,trust=.05):
        result=search.linprog([0])
        return points+result.x[:-1].reshape(-1,2),size+result.x[-1]

    def fake_soft(self,points,radii,size,family,deadline,iterations=120):
        self.soft_requests.append((size,iterations))
        result=search.minimize(None)
        return result.x.reshape(-1,2)

    def result(self,points,size,seed):
        return {'instance_id':'synthetic','seed':seed,'objective':size,'best_points':points.tolist(),'best_size':size,
                'iteration':2,'rng_state':{'dummy':'saved'},'total_search_cpu_seconds':.1,
                'witness':{'family':'circles_in_circle','n':1,'container':{'radius':str(size)},
                           'objects':[{'x':str(points[0,0]),'y':'0','r':'1'}]}}

    def execute(self,arm,runner=None,targets=None):
        instance=dict(self.instance,local_solver_arm=arm,local_solver_targets=targets or [])
        observed=[]
        def default_runner(payload,seed,seconds,path,progress):
            p,size=search._linear_polish(self.points,self.radii,3.,'circles_in_circle',float('inf'),.05)
            polished=search._soft_polish(p,self.radii,size,'circles_in_circle',float('inf'))
            progress(self.result(polished,float(polished[0,0]+1),seed))
            return json.loads(Path(path).read_text())
        with patch.object(search,'_linear_polish',side_effect=self.fake_linear) as linear, \
             patch.object(search,'_soft_polish',side_effect=self.fake_soft) as soft, \
             patch.object(search,'linprog',return_value=self.lp) as lp, \
             patch.object(search,'minimize',return_value=self.lbfgs) as lbfgs, \
             patch.object(search,'_feasible',side_effect=lambda p,r,f:(p.copy(),float(p[0,0]+1))), \
             patch.object(search,'run_search',side_effect=runner or default_runner):
            result=module.run_local_solver(instance,17,10,self.path,observed.append)
            self.assertIs(search._linear_polish,linear);self.assertIs(search._soft_polish,soft)
            self.assertIs(search.linprog,lp);self.assertIs(search.minimize,lbfgs)
        self.assertEqual(observed[-1],result)
        return result

    def test_baseline_preserves_selection_and_instruments_results(self):
        result=self.execute('baseline');d=result['local_solver_v2']
        self.assertEqual(result['objective'],2.8)
        self.assertEqual(d['settings']['operators'],list(module.DEFAULT_OPERATORS))
        self.assertEqual(d['counters']['lp_interpolants'],13)
        self.assertEqual(d['counters']['soft_nfev'],9)
        self.assertEqual(d['counters']['soft_nit'],7)
        self.assertEqual(d['events'][0]['actual_trust'],.05)
        self.assertEqual(d['events'][0]['trust_update'],'disabled')
        self.assertEqual(d['events'][-1]['solver']['objective'],1e-12)
        self.assertNotIn('soft_cleanup_lp_calls',d['counters'])

    def test_soft_cleanup_only_arm_adds_one_lp_and_no_adaptive_trust(self):
        result=self.execute('soft_lp');d=result['local_solver_v2']
        self.assertAlmostEqual(result['objective'],2.7)
        self.assertEqual(d['counters']['soft_cleanup_lp_calls'],1)
        self.assertEqual(d['counters']['soft_cleanup_accepted'],1)
        self.assertEqual(d['trust_multiplier'],1.)

    def test_adaptive_only_does_not_add_cleanup(self):
        d=self.execute('adaptive_trust')['local_solver_v2']
        self.assertEqual(d['trust_multiplier'],1.5)
        self.assertNotIn('soft_cleanup_lp_calls',d['counters'])
        self.assertEqual(d['events'][0]['trust_update'],'good_model_agreement')

    def test_relaxed_target_is_only_changed_solver_input(self):
        baseline=self.execute('baseline')['local_solver_v2']
        requested=self.soft_requests[-1][0]
        relaxed=self.execute('soft_target_relaxed')['local_solver_v2']
        expected=requested/(1-2e-5)*(1-2e-7)
        self.assertEqual(self.soft_requests[-1],(expected,120))
        self.assertGreater(expected,requested)
        event=relaxed['events'][-1]
        self.assertEqual(event['requested_size'],requested)
        self.assertEqual(event['actual_size'],expected)
        self.assertEqual(event['actual_relative_factor'],1-2e-7)
        self.assertEqual(event['requested_relative_factor'],1-2e-5)
        self.assertEqual(relaxed['settings']['soft_options'],baseline['settings']['soft_options'])
        self.assertEqual(relaxed['settings']['operators'],baseline['settings']['operators'])
        self.assertEqual(relaxed['trust_multiplier'],1.)
        self.assertEqual(relaxed['counters']['lp_interpolants'],13)
        self.assertNotIn('soft_cleanup_lp_calls',relaxed['counters'])
        self.assertEqual(baseline['events'][-1]['actual_size'],baseline['events'][-1]['requested_size'])

    def test_update_shrinks_on_rejection_or_short_alpha_and_is_bounded(self):
        self.assertEqual(module.adapt_trust(1.,0.,.01,0.)[0],.5)
        self.assertEqual(module.adapt_trust(1.,1/128,.01,.00001)[0],.5)
        self.assertEqual(module.adapt_trust(4.,1.,.01,.01)[0],4.)
        self.assertEqual(module.adapt_trust(1/256,0.,.01,0.)[0],1/256)

    def test_checkpoint_resume_accumulates_stats_and_restores_trust(self):
        first=self.execute('adaptive_trust');second=self.execute('adaptive_trust')
        self.assertEqual(second['local_solver_v2']['counters']['lp_calls'],1)
        self.assertEqual(second['local_solver_v2']['total_counters']['lp_calls'],2)
        self.assertAlmostEqual(second['local_solver_v2']['events'][0]['actual_trust'],.075)
        self.assertEqual(first['rng_state'],second['rng_state'])

    def test_target_witness_bound_and_hash_are_saved_once(self):
        result=self.execute('baseline',targets=['14/5']);hit=result['local_solver_v2']['target_hits']['14/5']
        p=Path(hit['witness_path']);data=p.read_bytes()
        self.assertEqual(hit['candidate_bound_exact'],'14/5')
        self.assertEqual(hit['status'],'pending independent geometry verification')
        self.execute('baseline',targets=['14/5']);self.assertEqual(p.read_bytes(),data)

    def test_deadline_interrupt_records_and_restores(self):
        def runner(payload,seed,seconds,path,progress):
            with self.assertRaises(search.BudgetExpired):
                search._linear_polish(self.points,self.radii,3.,'circles_in_circle',-1)
            progress(self.result(self.points,3.,seed))
            return json.loads(Path(path).read_text())
        d=self.execute('baseline',runner)['local_solver_v2']
        self.assertEqual(d['counters']['lp_deadline_interruptions'],1)
        self.assertFalse(d['events'][0]['solver']['returned'])

    def test_family_and_radius_rejections(self):
        for change in ({'family':'circles_in_square'},{'radii_mode':'prescribed'},{'radii':['2']}):
            with self.assertRaises(ValueError):module.run_local_solver(dict(self.instance,**change),17,0,self.path)

    def test_exception_restores_all_originals(self):
        originals=[search._linear_polish,search._soft_polish,search.linprog,search.minimize]
        with patch.object(search,'run_search',side_effect=RuntimeError('test')):
            with self.assertRaises(RuntimeError):module.run_local_solver(self.instance,17,0,self.path)
        self.assertEqual(originals,[search._linear_polish,search._soft_polish,search.linprog,search.minimize])

if __name__=='__main__':unittest.main()
