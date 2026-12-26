import unittest
from fractions import Fraction
from packing_engine.repair import sqrt_upper, repair_circle_witness
from packing_engine.verify import verify_witness


class RationalRepairTests(unittest.TestCase):
    def test_sqrt_is_outward_and_grid_minimal(self):
        for value in ('0', '1', '2', '1/3', '100000000000000000001/7'):
            r = Fraction(value)
            q = 10**20
            upper = sqrt_upper(r, q)
            self.assertGreaterEqual(upper*upper, r)
            if upper:
                self.assertLess((upper-Fraction(1,q))**2, r)

    def test_tiny_source_defects_repaired_exactly(self):
        w = {'family': 'circles_in_circle', 'n': 2, 'container': {'radius': '2'},
             'objects': [{'x': '-0.999999999999999999999999', 'y': '0', 'r': '1'},
                         {'x': '1', 'y': '0', 'r': '1'}]}
        self.assertFalse(verify_witness(w)['valid'])
        repaired, metadata = repair_circle_witness(w)
        self.assertTrue(verify_witness(repaired)['valid'])
        self.assertEqual([o['r'] for o in repaired['objects']], ['1', '1'])
        self.assertGreater(Fraction(metadata['dilation']), 1)


if __name__ == '__main__':
    unittest.main()
