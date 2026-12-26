"""Regression checks for benchmark precision, independent of numerical search."""
import unittest
from decimal import Decimal
from fractions import Fraction
from packing_engine.catalogue import printed_interval, spread

class CataloguePrecisionTests(unittest.TestCase):
    def test_thirty_place_interval_never_collapses(self):
        text='0.090235200288473715727578780782'
        interval=printed_interval(text)
        lo,hi=map(Fraction,(interval['lower'],interval['upper']))
        self.assertEqual(hi-lo,Fraction(2,10**30))
        self.assertLess(lo,Fraction(text));self.assertGreater(hi,Fraction(text))
    def test_truncation_interval(self):
        interval=printed_interval('2.03271',True)
        self.assertEqual(Fraction(interval['lower']),Fraction(203271,100000))
        self.assertEqual(Fraction(interval['upper']),Fraction(203272,100000))
    def test_sampling_is_unique_and_spans_requested_range(self):
        values=spread(list(range(100,1601)),90)
        self.assertEqual(len(set(values)),90)
        self.assertEqual((values[0],values[-1]),(100,1600))

if __name__=='__main__':unittest.main()
