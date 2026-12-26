import unittest,tempfile,json,math
from pathlib import Path
import numpy as np
from packing_engine.l42_source_branch_v1 import accept_branch,snapped,checked_json,poses_from_witness

class SourceBranchTests(unittest.TestCase):
    def test_nonincumbent_branch_is_not_discarded(self):
        self.assertEqual(accept_branch(10.5,11,'10'),(True,False))
        self.assertEqual(accept_branch(9.5,10.5,'10'),(True,True))
        self.assertEqual(accept_branch(12,11,'10'),(False,False))
    def test_octant_snap_preserves_translations(self):
        p=np.array([[1,2,.8],[3,4,-1.6]]);q=snapped(p)
        np.testing.assert_equal(q[:,:2],p[:,:2]);np.testing.assert_allclose(q[:,2],[math.pi/4,-math.pi/2]);np.testing.assert_equal(p[:,2],[.8,-1.6])
    def test_exact_witness_anchor_convention(self):
        p=poses_from_witness({'objects':[{'x':'1/3','y':'2/7','rotation':{'cos':'0','sin':'1'}}]})
        np.testing.assert_allclose(p,[[1/3,2/7,math.pi/2]])
    def test_source_hash_failure(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'source.json';p.write_text('{}')
            with self.assertRaisesRegex(ValueError,'hash'):checked_json({'path':str(p),'sha256':'bad'})

if __name__=='__main__':unittest.main()
