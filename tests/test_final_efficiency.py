"""Reporting provenance tests; no geometric search or proof reruns."""
import hashlib,json,tempfile,unittest
from pathlib import Path
from packing_engine.analysis.final_efficiency import resolve_contraction_parent

class ContractionParentTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.folder=self.root/'dossier';self.folder.mkdir()
        self.witness={'container':{'radius':'3'},'n':1,'objects':[{'x':'0','y':'0','r':'1'}]}
        self.proof={'parent_witness_sha256':hashlib.sha256(json.dumps(self.witness,sort_keys=True,separators=(',',':')).encode()).hexdigest(),'previous_radius':'3'}
        (self.folder/'contraction_proof.json').write_text(json.dumps(self.proof))
    def test_embedded_parent_selected_not_starting_configuration(self):
        (self.folder/'search_experiment.json').write_text(json.dumps({'result':{'witness':self.witness}}))
        (self.folder/'starting_configuration.json').write_text(json.dumps({'container':{'radius':'99'}}))
        witness,proof,provenance=resolve_contraction_parent(self.root,'dossier')
        self.assertEqual(witness,self.witness)
        self.assertEqual(provenance['parent_witness'],'dossier/search_experiment.json#/result/witness')
    def test_modified_parent_rejected(self):
        self.witness['objects'][0]['x']='1'
        (self.folder/'parent_witness.json').write_text(json.dumps(self.witness))
        with self.assertRaisesRegex(ValueError,'identity mismatch'):
            resolve_contraction_parent(self.root,'dossier')
    def test_wrong_proof_bound_rejected(self):
        self.proof['previous_radius']='4'
        (self.folder/'contraction_proof.json').write_text(json.dumps(self.proof))
        (self.folder/'parent_witness.json').write_text(json.dumps(self.witness))
        with self.assertRaisesRegex(ValueError,'objective mismatch'):
            resolve_contraction_parent(self.root,'dossier')

if __name__=='__main__':unittest.main()
