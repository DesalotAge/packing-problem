import copy,hashlib,tempfile,unittest
from fractions import Fraction as F
from pathlib import Path
from packing_engine.check_prescribed_public_cover import check_cover,quadratic_minimum


class PrescribedPublicCoverTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.path=Path(self.temp.name)/'source.txt';self.path.write_text('1 0 0\n2 10 10\n')
        self.cert={'n':2,'source_kind':'packomania_decimal_centers','source_sha256':hashlib.sha256(self.path.read_bytes()).hexdigest(),
                   'minimum_scale_squared':'9/200','scale_lower':'1/5','scale_grid':'10','candidate_side':'49/10',
                   'cover':[{'left':'0','right':'1','axis':0,'i':1,'j':0}],'unresolved':[]}
    def tearDown(self):self.temp.cleanup()
    def test_complete_exact_cover(self):self.assertTrue(check_cover(self.cert,self.path)['valid'])
    def test_quadratic_interior_minimum_not_just_endpoints(self):
        self.assertEqual(quadratic_minimum((F(6,25),F(-1),F(1)),F(0),F(1)),F(-1,100))
    def test_gap_in_cover_rejected(self):
        self.cert['cover']=[{'left':'0','right':'1/3','axis':0,'i':1,'j':0},{'left':'1/2','right':'1','axis':0,'i':1,'j':0}]
        with self.assertRaises(AssertionError):check_cover(self.cert,self.path)
    def test_excessive_lower_scale_rejected(self):
        self.cert['scale_lower']='1/4'
        with self.assertRaises(AssertionError):check_cover(self.cert,self.path)
    def test_false_projection_monotonicity_rejected(self):
        self.cert['candidate_side']='1/10';self.cert['cover'][0].update(i=0,j=1)
        with self.assertRaises(AssertionError):check_cover(self.cert,self.path)
    def test_unresolved_cover_cannot_pass(self):
        self.cert['unresolved']=[{'left':'0','right':'1'}]
        self.assertFalse(check_cover(self.cert,self.path)['valid'])
    def test_source_identity_is_required(self):
        self.path.write_text('1 0 0\n2 11 10\n')
        with self.assertRaises(AssertionError):check_cover(self.cert,self.path)


if __name__=='__main__':unittest.main()
