import unittest
from fractions import Fraction
from packing_engine.exact_bounds import RadicalParser
class ExactSourceBoundsTests(unittest.TestCase):
    def test_rational_expression_is_exact(self):
        z=RadicalParser('5/2').parse();self.assertEqual(z.lo,z.hi);self.assertEqual(z.lo,Fraction(5,2))
    def test_radical_brackets_exactly(self):
        z=RadicalParser('√17').parse();self.assertLessEqual(z.lo*z.lo,17);self.assertGreaterEqual(z.hi*z.hi,17)
    def test_implicit_multiplication(self):
        a=RadicalParser('3(6 + 5√2)/8').parse();b=RadicalParser('18/8+15*√2/8').parse();self.assertEqual((a.lo,a.hi),(b.lo,b.hi))
    def test_no_arbitrary_evaluation(self):
        with self.assertRaises(ValueError):RadicalParser('__import__("os")').parse()
if __name__=='__main__':unittest.main()
