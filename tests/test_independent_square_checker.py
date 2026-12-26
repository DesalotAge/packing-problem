import copy
import unittest
from packing_engine.independent_square_circle_checker import check,decimal_ratio


class IndependentSquareCheckerTests(unittest.TestCase):
    def witness(self):
        return {'family':'circles_in_square','n':2,'object_radius':'1','container':{'side':'4'},
                'objects':[{'x':'1','y':'1','r':'1'},{'x':'3','y':'1','r':'1'}]}

    def test_exact_tangency(self):
        result=check(self.witness(),2)
        self.assertTrue(result['valid']);self.assertEqual(result['pair_checks'],1)
        self.assertEqual(result['minimum_containment_linear_slack_exact'],'0')
        self.assertEqual(result['minimum_pair_squared_slack_exact'],'0')

    def test_tiny_overlap_and_escape_rejected(self):
        w=self.witness();w['objects'][1]['x']='2.9999999999999999999999999999999999999999'
        with self.assertRaisesRegex(ValueError,'overlap'):check(w,2)
        w=self.witness();w['objects'][0]['x']='0.9999999999999999999999999999999999999999'
        with self.assertRaisesRegex(ValueError,'containment'):check(w,2)

    def test_prescribed_radius_set_bound_exactly(self):
        w={'family':'heterogeneous_circles_in_square','n':2,'prescribed_radii':['1','2'],'container':{'side':'6'},
           'objects':[{'x':'1','y':'2','r':'1'},{'x':'4','y':'2','r':'2'}]}
        self.assertTrue(check(w,2,prescribed=True)['valid'])
        w['prescribed_radii'][1]='1.9999999999999999999999999999999'
        w['objects'][1]['r']=w['prescribed_radii'][1]
        with self.assertRaisesRegex(ValueError,'Prescribed radii'):check(w,2,prescribed=True)

    def test_wrong_count_equal_radius_and_origin_rejected(self):
        w=self.witness()
        with self.assertRaisesRegex(ValueError,'count'):check(w,3)
        w['object_radius']='0.5'
        with self.assertRaisesRegex(ValueError,'radius'):check(w,2)
        w=self.witness();w['container']['origin']=['0','0']
        with self.assertRaisesRegex(ValueError,'specified by side only'):check(w,2)

    def test_no_json_float_and_exact_decimal_parser(self):
        self.assertEqual(decimal_ratio('-1.25e-2'),(-1,80))
        self.assertEqual(decimal_ratio('3.000000000000000000000000000001'),(3000000000000000000000000000001,1000000000000000000000000000000))
        for value in (1.0,True,'NaN','Infinity'):
            with self.assertRaises(ValueError):decimal_ratio(value)

    def test_sub_machine_precision_source_comparison(self):
        w=self.witness()
        a=check(w,2,benchmark_interval={'lower':'4','upper':'4.0000000000000000000001'})
        self.assertFalse(a['comparison']['strictly_better_than_entire_supplied_interval'])
        a=check(w,2,benchmark_interval={'lower':'4.0000000000000000000001','upper':'4.0000000000000000000002'})
        self.assertTrue(a['comparison']['strictly_better_than_entire_supplied_interval'])
        self.assertEqual(a['comparison']['improvement_below_lower_endpoint_exact'],'1/10000000000000000000000')
        self.assertFalse(a['novelty_verified'])


if __name__=='__main__':unittest.main()
