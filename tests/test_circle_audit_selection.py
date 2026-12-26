import json
from pathlib import Path
import tempfile
import unittest
from packing_engine.sources.audit_circle_batch import select_cases


class SelectionTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        self.folder=self.root/'results/certified/cci-2-round-1-seed-1';self.folder.mkdir(parents=True)
        self.w={'family':'circles_in_circle','n':2,'container':{'radius':'2'},'objects':[{'x':'-1','y':'0','r':'1'},{'x':'1','y':'0','r':'1'}]}
        self.save()
    def tearDown(self):self.temp.cleanup()
    def save(self):(self.folder/'witness.json').write_text(json.dumps(self.w))
    def test_legacy_and_explicit_identical(self):
        a=select_cases([2],root=self.root);b=select_cases(folders=[self.folder],root=self.root)
        self.assertEqual(a,b)
    def test_count_guard(self):
        self.w['n']=3;self.save()
        with self.assertRaises(ValueError):select_cases(folders=[self.folder],root=self.root)
    def test_radii_guard(self):
        self.w['objects'][0]['r']='2';self.save()
        with self.assertRaises(ValueError):select_cases([2],root=self.root)
    def test_outside_and_duplicate(self):
        with self.assertRaises(ValueError):select_cases(folders=[self.root],root=self.root)
        with self.assertRaises(ValueError):select_cases(folders=[self.folder,self.folder],root=self.root)
    def test_metadata_guard(self):
        (self.folder/'assessment.json').write_text(json.dumps({'instance_id':'cci-3'}))
        with self.assertRaises(ValueError):select_cases([2],root=self.root)


if __name__=='__main__':unittest.main()
