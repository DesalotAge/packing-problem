import unittest
import numpy as np
from packing_engine.square_structures_v1 import (partitions,corner_rebuild,coherent_band,square_gaps,cluster_reinsert,adjacent_transfer)


class SquareStructuresTests(unittest.TestCase):
    def test_partitions_are_actual_distinct_row_structures(self):
        rows=list(partitions(8))
        self.assertEqual(len(rows),22)
        self.assertTrue(all(sum(p)==8 and list(p)==sorted(p,reverse=True) for p in rows))

    def test_corner_reconstruction_count_and_disjoint_rows(self):
        p=np.array([(x,y,.1) for x in range(4) for y in range(4)],float)
        q,event=corner_rebuild(p,8.,np.random.default_rng(2))
        selected=event['selected'];self.assertEqual(sum(event['partition']),len(selected))
        self.assertFalse(np.array_equal(q[:,:2],p[:,:2]))
        for i in selected:
            others=q[[j for j in selected if j!=i]]
            self.assertGreaterEqual(square_gaps(q[i],others).min(),-1e-14)
        untouched=[i for i in range(len(p)) if i not in selected]
        np.testing.assert_array_equal(q[untouched],p[untouched])

    def test_band_centers_and_angles_rotate_rigidly(self):
        p=np.array([[-2,0,0],[-1,0,0],[0,0,0],[1,0,0],[2,0,0]],float)
        q,event=coherent_band(p,np.random.default_rng(1),angle=.1)
        self.assertEqual(len(event['selected']),5)
        self.assertFalse(np.array_equal(q[:,:2],p[:,:2]))
        np.testing.assert_allclose(np.linalg.norm(q[:,None,:2]-q[None,:,:2],axis=-1),np.linalg.norm(p[:,None,:2]-p[None,:,:2],axis=-1),atol=1e-14)
        np.testing.assert_allclose(q[:,2],.1)

    def test_sat_rotated_square_detects_overlap(self):
        candidate=np.array([0.,0.,0.])
        gaps=square_gaps(candidate,np.array([[1.,0.,0.],[.9,0.,0.],[1.,0.,np.pi/4]]))
        self.assertAlmostEqual(gaps[0],0.)
        self.assertLess(gaps[1],0.)
        self.assertLess(gaps[2],0.)

    def test_reinsertion_and_neighbor_counts(self):
        p=np.array([[-1.,-1.,0.],[1.,1.,0.],[1.,-1.,0.]])
        q,event=cluster_reinsert(p,4.,np.random.default_rng(3),count=2)
        self.assertEqual(q.shape,p.shape);self.assertEqual(len(event['insertions']),2)
        more,_=adjacent_transfer(p,4,4.,np.random.default_rng(4))
        self.assertEqual(len(more),4)
        self.assertGreaterEqual(square_gaps(more[-1],more[:-1]).min(),-1e-14)
        less,_=adjacent_transfer(p,2,4.,np.random.default_rng(4))
        self.assertEqual(len(less),2)
        with self.assertRaises(ValueError):adjacent_transfer(p,5,4.,np.random.default_rng(4))

if __name__=='__main__':unittest.main()
