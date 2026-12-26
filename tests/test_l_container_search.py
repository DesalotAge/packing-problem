import unittest,time,tempfile,json
from unittest.mock import patch
from pathlib import Path
import numpy as np
from packing_engine.l_container_search_v1 import reptile_initial,containment_size,repair,witness,integer_initial,fixed_angle_lp,run_l_container
from packing_engine.verify_l_container_v1 import verify_instance


def instance(n):
    return {'id':f'test-L-{n}','family':'polygons_in_nonconvex','n':n,'shape':{'kind':'l_tromino','unit':'1'},
            'container_shape':{'kind':'l_tromino'},'objective':'minimize','objective_quantity':'container_side'}


class LContainerSearchTests(unittest.TestCase):
    def test_diagonal_crossing(self):
        diamond=np.array([[0,2],[2,0],[4,2],[2,4]],dtype=float)
        self.assertEqual(containment_size([[diamond]]),3)
    def test_reptile_exact_count_and_canonical_binding(self):
        for n in (1,4,6,17):
            p,s=reptile_initial(n);self.assertEqual(len(p),n)
            p,s=repair(p)
            result=verify_instance(witness(p,s),instance(n))
            self.assertTrue(result['valid'],result['errors'])
    def test_integer_initializer_cell_validity(self):
        p,detail=integer_initial(6,time.process_time()+.4)
        self.assertIsNotNone(p,detail)
        p,s=repair(p);self.assertLess(s,3.01)
        result=verify_instance(witness(p,s),instance(6))
        self.assertTrue(result['valid'],result['errors'])
    def test_fixed_angle_lp_actual_contraction(self):
        p=np.array([[.1,.1,0.]])
        q,detail=fixed_angle_lp(p,1.2,time.process_time()+.3,trust=.3)
        q,s=repair(q)
        self.assertTrue(detail['has_solution']);self.assertLess(s,1.01)
        self.assertTrue(verify_instance(witness(q,s),instance(1))['valid'])
    def test_checkpoint_restart_no_search_budget(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'state.json';inst=instance(4)
            a=run_l_container(inst,11,0,path);b=run_l_container(inst,11,0,path)
            self.assertEqual(a['rng_state'],b['rng_state'])
            self.assertEqual(a['objective'],b['objective'])
            self.assertEqual(b['initialization'],'checkpoint')
            self.assertEqual(a['operators'],{})
            self.assertTrue(verify_instance(b['witness'],inst)['valid'])
            self.assertEqual(json.loads(path.read_text())['instance_id'],inst['id'])
    def test_rejected_source_falls_back_inside_deadline(self):
        with tempfile.TemporaryDirectory() as d:
            inst=instance(1);inst['l_diagram_target']={'path':'missing','sha256':'no','url':'source'}
            with patch('packing_engine.l_diagram_seed_v1.extract',side_effect=ValueError('ambiguous source')), patch('packing_engine.l_container_search_v1.integer_initial',return_value=(None,{'status':'test_skip'})):
                out=run_l_container(inst,1,.035,Path(d)/'state.json')
            self.assertEqual(out['source_provenance']['status'],'rejected')
            self.assertIn('diagram_initializer',out['initializers_completed'])
            self.assertTrue(verify_instance(out['witness'],inst)['valid'])
    def test_notch_is_checked_independently(self):
        p=np.array([[2,2,0.]])
        self.assertFalse(verify_instance(witness(p,2),instance(1))['valid'])
    def test_optional_image_dependency_absence_preserves_fallback(self):
        with tempfile.TemporaryDirectory() as d:
            inst=instance(1);inst['l_diagram_target']={'path':'missing','sha256':'no','url':'source'}
            with patch('packing_engine.l_diagram_seed_v1.extract',side_effect=ImportError('optional cv2 absent')), patch('packing_engine.l_container_search_v1.integer_initial',return_value=(None,{'status':'test_skip'})):
                out=run_l_container(inst,1,.035,Path(d)/'state.json')
            self.assertEqual(out['source_provenance']['status'],'rejected')
            self.assertIn('optional cv2',out['source_provenance']['reason'])
            self.assertTrue(verify_instance(out['witness'],inst)['valid'])

if __name__=='__main__':unittest.main()
