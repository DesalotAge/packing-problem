import json
import tempfile
import unittest
from pathlib import Path
import numpy as np
from packing_engine.search import run_search, _feasible, structural_square_family
from packing_engine.geometry import sat_overlap, convex_parts

class SearchTests(unittest.TestCase):
    def test_circle_repair(self):
        p,size=_feasible(np.array([[0.,0.],[1.9,0.]]),np.ones(2),'circles_in_square')
        self.assertGreaterEqual(np.linalg.norm(p[0]-p[1]),2)
        self.assertGreater(size,2)
    def test_checkpoint_transfer(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'state.json'
            instance={'id':'circle-test','family':'circles_in_circle','n':7}
            a=run_search(instance,19,.1,path)
            b=run_search(instance,20,.1,path)
            self.assertLessEqual(b['objective'],a['objective'])
            self.assertEqual(b['initialization'],'checkpoint')
            self.assertEqual(json.loads(path.read_text())['seed'],20)
    def test_polygon_search(self):
        with tempfile.TemporaryDirectory() as directory:
            result=run_search({'id':'square-test','family':'squares_in_square','n':4},2,.25,Path(directory)/'state.json')
            self.assertLess(result['objective'],2.03)
            for obj in result['witness']['objects']:self.assertIn('rotation',obj)
    def test_preserves_rational_radii(self):
        from packing_engine.verify import verify_witness
        with tempfile.TemporaryDirectory() as directory:
            result=run_search({'id':'rational','family':'circles_in_circle','n':3,'radii':['1/3','2/3','1']},3,.1,Path(directory)/'state.json')
            self.assertEqual(result['witness']['prescribed_radii'],['1/3','2/3','1'])
            self.assertTrue(verify_witness(result['witness'])['valid'])
    def test_nonconvex_separation(self):
        a=convex_parts('l_tromino');b=convex_parts('l_tromino',(3,0))
        self.assertTrue(all(sat_overlap(x,y)<0 for x in a for y in b))
    def test_interval_polygon_round_trip(self):
        from packing_engine.verify import verify_instance
        for shape,container_sides in [({'kind':'regular_polygon','sides':5,'side':'1'},3),({'kind':'l_tromino','side':'1'},6)]:
            instance={'id':'interval-'+str(container_sides),'family':'polygons_in_polygon','n':5,
                      'shape':shape,'container_shape':{'kind':'regular_polygon','sides':container_sides},
                      'objective':'minimize','objective_quantity':'container_side'}
            with tempfile.TemporaryDirectory() as directory:
                result=run_search(instance,4,.1,Path(directory)/'state.json')
                certificate=verify_instance(result['witness'],instance)
                self.assertTrue(certificate['valid'],certificate['errors'])
    def test_structural_grid(self):
        self.assertEqual(len(structural_square_family(11)['objects']),121)

if __name__=='__main__': unittest.main()
