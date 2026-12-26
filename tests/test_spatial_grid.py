import unittest
import numpy as np
from packing_engine.spatial_grid_v1 import uniform_grid_pairs


def exhaustive(points, cutoff):
    return [(i,j) for i in range(len(points)) for j in range(i+1,len(points))
            if np.hypot(*(points[i]-points[j])) <= cutoff]


class SpatialGridTests(unittest.TestCase):
    def check(self, points, cutoff):
        points=np.asarray(points,dtype=float).reshape(-1,2)
        got=uniform_grid_pairs(points,cutoff)
        self.assertEqual(got.shape[1],2)
        self.assertEqual(list(map(tuple,got)),exhaustive(points,cutoff))
    def test_empty_single_duplicates_zero(self):
        for p in ([],[[1,2]],[[0,0],[0,0],[1,0],[0,0]]):
            for r in (0,1): self.check(p,r)
    def test_negative_boundary_and_rounding(self):
        p=[[0,0],[1,0],[-1,0],[0,-1],[-1,-1],[np.nextafter(1.,0.),0],[2,0]]
        self.check(p,1)
        self.check(np.asarray(p)*1e-100,1e-100)
    def test_exact_count_and_cutoff(self):
        p=np.column_stack((np.arange(9),np.zeros(9)))
        self.assertEqual(len(uniform_grid_pairs(p,1)),8)
        self.assertEqual(len(uniform_grid_pairs(p,np.nextafter(1.,0.))),0)
    def test_random_exhaustive(self):
        rng=np.random.default_rng(81732)
        for n in (2,37,100):
            for r in (0,.05,.5,2,10): self.check(rng.uniform(-3,3,(n,2)),r)
    def test_invalid(self):
        for p,r in [([[np.nan,0]],1),([[0,0]],-1),([[0,0]],np.inf),([1,2],1)]:
            with self.assertRaises(ValueError): uniform_grid_pairs(p,r)

if __name__=='__main__': unittest.main()
