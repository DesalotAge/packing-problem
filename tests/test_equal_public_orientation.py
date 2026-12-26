import copy,unittest
from fractions import Fraction as F
from packing_engine.check_equal_public_orientation import minimum_from_cover

class EqualPublicOrientationTests(unittest.TestCase):
    points=[(0,0),(1,0),(1,1),(0,1)]
    intervals=[{'left':[1,0],'right':[0,1],'support_p':[1,1],'support_q':[-1,1]}]
    def test_complete_square(self):self.assertEqual(minimum_from_cover(self.points,self.intervals)[0],F(1))
    def test_crossing_rectangle(self):
        p=[(0,0),(10,0),(10,2),(0,2)];c=copy.deepcopy(self.intervals);c[0].update(support_p=[10,2],support_q=[-10,2])
        self.assertEqual(minimum_from_cover(p,c)[0],72)
    def test_line(self):
        c=copy.deepcopy(self.intervals);c[0].update(support_p=[10,0],support_q=[-10,0])
        self.assertEqual(minimum_from_cover([(0,0),(10,0)],c)[0],50)
    def test_gap_rejected(self):
        c=copy.deepcopy(self.intervals);c[0]['right']=[1,1]
        with self.assertRaises(AssertionError):minimum_from_cover(self.points,c)
    def test_false_support_rejected(self):
        c=copy.deepcopy(self.intervals);c[0]['support_p']=[1,0]
        with self.assertRaises(AssertionError):minimum_from_cover(self.points,c)
    def test_interior_support_not_sufficient(self):
        # Diamond changes support within this unsplit interval.
        c=copy.deepcopy(self.intervals);c[0].update(support_p=[7,1],support_q=[-1,7])
        with self.assertRaises(AssertionError):minimum_from_cover([(0,0),(3,4),(-1,7),(-4,3)],c)
if __name__=='__main__':unittest.main()
