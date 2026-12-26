import copy
import unittest
from packing_engine.verify_l_container_v1 import verify_instance

OUTLINE=[[0,0],[2,0],[2,1],[1,1],[1,2],[0,2]]
PARTS=[[[0,0],[2,0],[2,1],[0,1]],[[0,1],[1,1],[1,2],[0,2]]]


def case():
    instance={'id':'known-unit-L','n':1,'family':'polygons_in_nonconvex',
              'shape':{'kind':'l_tromino','unit':'1','canonical_outline':copy.deepcopy(OUTLINE),'convex_parts':copy.deepcopy(PARTS)},
              'container_shape':{'kind':'l_tromino','unit_outline':copy.deepcopy(OUTLINE),'canonical_origin':[0,0],'scale_parameter':'S'},
              'objective':'minimize','objective_quantity':'container_side'}
    witness={'n':1,'family':'polygons_in_nonconvex','shape':'L_tromino',
             'container':{'kind':'L_tromino','side':'1'},'objects':[{'x':'0','y':'0'}]}
    return witness,instance


class IndependentLContainerAuditTests(unittest.TestCase):
    def assert_rejected(self,w,c):
        result=verify_instance(w,c)
        self.assertFalse(result['valid']);self.assertFalse(result['canonical_binding_valid'])

    def test_declared_canonical_metadata_and_objective(self):
        w,c=case();r=verify_instance(w,c);self.assertTrue(r['valid'],r['errors'])
        self.assertEqual(r['objective_name'],'container_side')
        self.assertEqual(r['geometric_parameter'],'container_short_side')
        self.assertEqual(r['instance_sha256'],r['canonical_instance_sha256'])

    def test_conflicting_dimension_aliases_cannot_hide(self):
        w,c=case();c['shape']['side']='2';self.assert_rejected(w,c)

    def test_false_declared_outline_cannot_bind(self):
        w,c=case();c['shape']['canonical_outline'][3]=[2,2];self.assert_rejected(w,c)

    def test_false_decomposition_cannot_bind(self):
        w,c=case();c['shape']['convex_parts'][0][2]=[2,'1/2'];self.assert_rejected(w,c)

    def test_false_container_outline_cannot_bind(self):
        w,c=case();c['container_shape']['unit_outline'][3]=[2,2];self.assert_rejected(w,c)

    def test_shifted_container_origin_cannot_bind(self):
        w,c=case();c['container_shape']['canonical_origin']=['1/100000000000000000000',0];self.assert_rejected(w,c)

    def test_rescaled_container_cannot_bind(self):
        for key,value in [('unit','2'),('scale_parameter','2*S')]:
            w,c=case();c['container_shape'][key]=value;self.assert_rejected(w,c)

    def test_malformed_or_unsupported_geometry_descriptor_rejects(self):
        w,c=case();c['shape']=[];self.assert_rejected(w,c)
        w,c=case();c['shape']['scale']='1/2';self.assert_rejected(w,c)

    def test_exact_metadata_rejects_floating_coordinates(self):
        w,c=case();c['container_shape']['unit_outline'][0][0]=0.0;self.assert_rejected(w,c)

    def test_contact_at_notch_corner_is_allowed(self):
        w,c=case();w['container']['side']='2';w['objects'][0].update(x='1',y='1')
        self.assertTrue(verify_instance(w,c)['valid'])

if __name__=='__main__':unittest.main()
