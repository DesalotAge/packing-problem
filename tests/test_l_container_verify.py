import copy
import unittest
from packing_engine.verify_l_container_v1 import verify_instance,disjoint


def canonical(n):
    return {'id':f'L-in-L-{n}','n':n,'family':'polygons_in_nonconvex','shape':{'kind':'l_tromino','unit':'1'},
            'container_shape':{'kind':'l_tromino'},'objective':'minimize','objective_quantity':'container_side'}


def witness(objects,side):
    return {'n':len(objects),'family':'polygons_in_nonconvex','shape':'L_tromino','container':{'kind':'L_tromino','side':side},'objects':objects}


class LContainerVerificationTests(unittest.TestCase):
    def test_self_tiling_tangency(self):
        r=verify_instance(witness([{'x':'0','y':'0'}],'1'),canonical(1))
        self.assertTrue(r['valid'],r['errors']);self.assertEqual(r['checks']['notch_piece_separations'],2)

    def test_four_reptile_tiling_and_complete_pair_counts(self):
        objects=[{'x':'0','y':'0'}, {'x':'4','y':'0','rotation':{'cos':'0','sin':'1'}},
                 {'x':'0','y':'4','rotation':{'cos':'0','sin':'-1'}},{'x':'1','y':'1'}]
        r=verify_instance(witness(objects,'2'),canonical(4));self.assertTrue(r['valid'],r['errors'])
        self.assertEqual(r['checks']['object_pairs'],6);self.assertEqual(r['checks']['convex_piece_pairs'],24)
        self.assertEqual(r['checks']['vertex_containments'],32)

    def test_nonaxis_rational_rotation(self):
        w=witness([{'x':'2','y':'1','rotation':{'cos':'3/5','sin':'4/5'}}],'5')
        self.assertTrue(verify_instance(w,canonical(1))['valid'])

    def test_arbitrarily_small_notch_escape_rejected(self):
        w=witness([{'x':'100000000000000000001/100000000000000000000','y':'100000000000000000001/100000000000000000000'}],'2')
        r=verify_instance(w,canonical(1));self.assertFalse(r['valid']);self.assertTrue(any('notch' in e for e in r['errors']))

    def test_notch_crossing_cannot_be_checked_by_vertices_alone(self):
        polygon=((0,2),(2,0),(4,2),(2,4));notch=((2,2),(4,2),(4,4),(2,4))
        self.assertTrue(all(x<=2 or y<=2 for x,y in polygon))
        self.assertFalse(disjoint(polygon,notch))

    def test_microoverlap_rejected(self):
        w=witness([{'x':'0','y':'0'},{'x':'199999999999999999999/100000000000000000000','y':'0'}],'4')
        r=verify_instance(w,canonical(2));self.assertFalse(r['valid']);self.assertTrue(any('overlap' in e for e in r['errors']))

    def test_outer_escape_rejected(self):
        w=witness([{'x':'-1/100000000000000000000','y':'0'}],'2')
        self.assertFalse(verify_instance(w,canonical(1))['valid'])

    def test_dimensions_and_canonical_identity_cannot_be_overridden(self):
        base=witness([{'x':'0','y':'0'}],'2')
        for mutation in ('rotation','float','scale','count','container','canonical_count','canonical_unit'):
            w=copy.deepcopy(base);c=canonical(1)
            if mutation=='rotation':w['objects'][0]['rotation']={'cos':'1','sin':'1/1000'}
            if mutation=='float':w['objects'][0]['x']=0.0
            if mutation=='scale':w['objects'][0]['scale']='1/2'
            if mutation=='count':w['n']=2
            if mutation=='container':w['container']['kind']='square'
            if mutation=='canonical_count':c['n']=True
            if mutation=='canonical_unit':c['shape']['unit']='2'
            self.assertFalse(verify_instance(w,c)['valid'],mutation)

if __name__=='__main__':unittest.main()
