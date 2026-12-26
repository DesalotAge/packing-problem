import copy
import unittest
from fractions import Fraction
from packing_engine.verify import verify_witness, verify_instance, _Interval, _isqrt_interval, _regular_vertices


class IntervalPolygonTests(unittest.TestCase):
    def witness(self, sides=5, container='square'):
        return {'family': 'polygons_in_'+container, 'n': 2,
                'shape': {'kind': 'regular_polygon', 'sides': sides, 'side': '1'},
                'container': {'side': '20', 'sides': 5} if container=='polygon' else {'side':'12'} if container=='square' else {'radius':'12'},
                'objects': [{'x': '3' if container=='square' else '-3', 'y': '6' if container=='square' else '0',
                             'rotation': {'cos':'3/5','sin':'4/5'}},
                            {'x':'8' if container=='square' else '3', 'y':'6' if container=='square' else '0'}]}

    def test_every_supported_shape_and_container(self):
        for sides in (3,4,5,6,8):
            for container in ('square','circle','polygon'):
                w=self.witness(sides,container)
                if container=='polygon':
                    for m in (3,4,5,6,8):
                        w['container']['sides']=m
                        c=verify_witness(w)
                        self.assertTrue(c['valid'],(sides,m,c))
                else:
                    c=verify_witness(w)
                    self.assertTrue(c['valid'],(sides,container,c))

    def test_overlap_and_escape_never_accepted(self):
        for sides in (3,5,6,8):
            w=self.witness(sides)
            w['objects'][1]=copy.deepcopy(w['objects'][0])
            self.assertFalse(verify_witness(w)['valid'])
            w=self.witness(sides,'polygon')
            w['objects'][1]['x']='100'
            self.assertFalse(verify_witness(w)['valid'])

    def test_actual_circumradius_and_not_inscribed_side(self):
        for sides,radius in ((5,'0.8'),(8,'1.3')):
            w=self.witness(sides,'circle')
            w['n']=1;w['objects']=[{'x':'0','y':'0'}]
            w['container']['radius']=radius
            self.assertFalse(verify_witness(w)['valid'])

    def test_indeterminate_exact_tangency_rejected(self):
        w=self.witness(6,'circle');w['n']=1;w['objects']=[{'x':'0','y':'0'}]
        w['container']['radius']='1'
        # Exact unit hexagon is admissible but interval dependency may prevent a
        # proof of its irrational tangencies; no tolerance may promote it.
        self.assertFalse(verify_witness(w)['valid'])
        w['container']['radius']='1.000000000000000000000000000001'
        self.assertTrue(verify_witness(w)['valid'])

    def test_canonical_shape_and_container_binding(self):
        w=self.witness(5,'polygon')
        instance={'id':'pentagon-example','n':2,'family':'polygons_in_polygon',
                  'shape':{'kind':'regular_polygon','sides':5,'side':'1'},
                  'container_shape':{'kind':'regular_polygon','sides':5},
                  'objective':'minimize','objective_quantity':'container_side'}
        self.assertTrue(verify_instance(w,instance)['valid'])
        instance['container_shape']['sides']=3
        self.assertFalse(verify_instance(w,instance)['valid'])

    def test_square_family_cannot_claim_triangular_objects(self):
        w=self.witness(3,'square')
        w['family']='squares_in_square'
        self.assertFalse(verify_witness(w)['valid'])

    def test_interval_square_root_has_sound_rational_endpoints(self):
        for lo,hi in (('2','2'),('1/3','7/8'),('0','1/100000000000000000000000000000000000001')):
            r=_isqrt_interval(_Interval(lo,hi))
            self.assertLessEqual(r.lo*r.lo,Fraction(lo))
            self.assertGreaterEqual(r.hi*r.hi,Fraction(hi))

    def test_unit_edge_enclosures(self):
        for n in (3,4,5,6,8):
            vs=_regular_vertices(n)
            for a,b in zip(vs,vs[1:]+vs[:1]):
                length=(a[0]-b[0]).square()+(a[1]-b[1]).square()
                self.assertLessEqual(length.lo,1)
                self.assertGreaterEqual(length.hi,1)


if __name__=='__main__':unittest.main()
