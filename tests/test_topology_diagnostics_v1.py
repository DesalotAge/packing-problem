import unittest
import json
from pathlib import Path
import tempfile
from packing_engine.topology_diagnostics_v1 import audit_archive, contact_graph, graph_signature


class TopologyTests(unittest.TestCase):
    def test_reordering_invariant(self):
        labels=['object']*4+['wall'];edges=[[0,1],[1,2],[2,3],[0,4]]
        permutation=[3,1,4,0,2];newlabels=[None]*5
        for i,j in enumerate(permutation):newlabels[j]=labels[i]
        self.assertEqual(graph_signature(labels,edges),graph_signature(newlabels,[[permutation[i],permutation[j]]for i,j in edges]))

    def test_same_degree_distinct_topology(self):
        cycle=[[i,(i+1)%6]for i in range(6)]
        triangles=[[0,1],[1,2],[2,0],[3,4],[4,5],[5,3]]
        a=graph_signature(['x']*6,cycle);b=graph_signature(['x']*6,triangles)
        self.assertEqual(a['degree_histogram'],b['degree_histogram'])
        self.assertNotEqual(a['wl_hash'],b['wl_hash'])

    def test_circles_boundary_and_tolerance(self):
        w={'family':'circles_in_square','n':2,'container':{'side':'5'},
           'objects':[{'x':'1','y':'1','r':'1'},{'x':'3.00005','y':'1','r':'1'}]}
        a=contact_graph(w,1e-4);b=contact_graph(w,1e-6)
        self.assertEqual(a['object_edge_count'],1);self.assertEqual(b['object_edge_count'],0)
        self.assertEqual(a['boundary_contact_count'],3)
        self.assertFalse(a['feasibility_certified'])
        w['objects'].reverse();self.assertEqual(a['signature'],contact_graph(w,1e-4)['signature'])

    def test_polygon_contact_and_violation(self):
        w={'family':'squares_in_square','shape':'unit_square','n':2,'container':{'side':'2'},
           'objects':[{'x':'0','y':'0'},{'x':'1','y':'0'}]}
        a=contact_graph(w);self.assertEqual(a['object_edge_count'],1);self.assertEqual(a['boundary_contact_count'],4)
        w['objects'][1]['x']='0.9';b=contact_graph(w)
        self.assertEqual(b['object_edge_count'],0);self.assertEqual(b['deep_overlap_pairs'],1)

    def test_compound_and_circle_wall(self):
        w={'family':'polygons_in_circle','shape':'L_tromino','n':1,'container':{'radius':'2'},'objects':[{'x':'0','y':'0'}]}
        a=contact_graph(w);self.assertEqual(a['deep_boundary_violations'],1)
        self.assertEqual(a['boundary_contact_count'],0)

    def test_compound_object_in_convex_square(self):
        w={'family':'nonconvex_in_square','shape':'L_tromino','n':1,'container':{'side':'3'},'objects':[{'x':'0','y':'0'}]}
        a=contact_graph(w)
        self.assertEqual(a['boundary_contact_count'],2)
        self.assertEqual(a['deep_boundary_violations'],0)

    def test_round_set_same_instance_archive(self):
        witness={'family':'circles_in_circle','n':1,'container':{'radius':'1'},'objects':[{'x':'0','y':'0','r':'1'}]}
        with tempfile.TemporaryDirectory() as temp:
            source=Path(temp)/'attempts.jsonl'
            source.write_text(''.join(json.dumps({'round':r,'kind':'search','status':'completed','instance_id':'one',
                'job_id':str(r),'instance':{'group':'A'},'result':{'witness':witness,'objective':1}})+'\n'for r in [1,2,3]))
            result=audit_archive(source,Path(temp)/'out',round_number=[1,2],cpu_limit=1)
            self.assertEqual(len(result['records']),2)
            self.assertEqual(result['same_instance_comparisons'][0]['distinct_wl_buckets_per_tolerance'],[1,1])


if __name__=='__main__':unittest.main()
