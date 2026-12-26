"""Synthetic identity fixtures; no real dossiers, converters or live manifests mutate."""
import copy,json,tempfile,unittest,shutil
from pathlib import Path
from unittest.mock import patch
from packing_engine import certified_circle_seeds_v2 as seeds

class CertifiedSeedRefreshTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
        self.manifest=self.root/'manifest.json';self.catalog=self.root/'catalog.jsonl';self.index=self.root/'index.json'
        self.instance={'id':'cci-1','n':1,'family':'circles_in_circle','objective':'minimize','objective_quantity':'container_radius','radii_mode':'equal'}
        self.catalog.write_text(json.dumps(self.instance)+'\n');self.folder=self.root/'dossier';self.folder.mkdir()
        self.w={'family':'circles_in_circle','n':1,'container':{'radius':'2'},'objects':[{'x':'0','y':'0','r':'1'}]}
        self.make_dossier(self.folder,self.instance,self.w)
        self.pilot=self.root/'pilot.json';self.pilot.write_text('immutable pilot bytes')
        self.m={'entries':[],'immutable_pilot_seed_hashes':{'pilot.json':seeds.file_sha(self.pilot)}}
        self.manifest.write_bytes(seeds.encoded(self.m));self.update_index([self.folder])
    def make_dossier(self,folder,inst,w):
        folder.mkdir(exist_ok=True);h=seeds.canonical(w);n=inst['n'];value=w['container']['radius']
        cert={'valid':True,'canonical_binding_valid':True,'errors':[],'instance_id':inst['id'],'instance_sha256':seeds.canonical(inst),
              'witness_sha256':h,'objective':value,'n':n,'family':'circles_in_circle','objective_name':'container_radius'}
        audit={'n':n,'candidate_radius':value,'candidate_witness_sha256':h,'novelty_audit_supports_improvement':True,'strict_strongest_gap_lower':'1'}
        (folder/'novelty_audit.json').write_bytes(seeds.encoded(audit))
        assessment={'instance_id':inst['id'],'category':'A','valid':True,'canonical_binding_valid':True,'novelty_verified':True,
                    'witness_sha256':h,'certified_objective':value,'source_audit_path':str(folder/'novelty_audit.json'),
                    'source_audit_sha256':seeds.file_sha(folder/'novelty_audit.json')}
        for f,d in [('instance',inst),('witness',w),('certificate',cert),('assessment',assessment)]:(folder/(f+'.json')).write_bytes(seeds.encoded(d))
    def update_index(self,folders):
        records=[]
        for folder in folders:
            inst=seeds.read(folder/'instance.json');w=seeds.read(folder/'witness.json')
            records.append({'instance_id':inst['id'],'n':inst['n'],'folder':str(folder),'family':'circles_in_circle','objective_sense':'minimize','objective_exact':w['container']['radius'],'witness_sha256':seeds.canonical(w)})
        self.index.write_bytes(seeds.encoded({'records':records}))
    def plan(self,folders=None):return seeds.plan_refresh(folders or [self.folder],root=self.root,manifest_path=self.manifest,catalog_path=self.catalog,index_path=self.index)
    @staticmethod
    def converter(w,root):return [[0.,0.]]*w['n'],float(seeds.Fraction(w['container']['radius'])),copy.deepcopy(w)
    def test_append_idempotence_history_and_immutable_pilot(self):
        raw=self.manifest.read_bytes();plan=self.plan()
        with patch.object(seeds,'convert_source',side_effect=self.converter) as convert:
            result=seeds.apply_plan(plan);manifest_after=self.manifest.read_bytes();again=seeds.apply_plan(plan)
            self.assertEqual(convert.call_count,1)
        self.assertEqual(result['changed'],['cci-1']);self.assertEqual(again['status'],'no_change')
        self.assertEqual(self.manifest.read_bytes(),manifest_after)
        self.assertEqual((self.root/result['previous_manifest_path']).read_bytes(),raw)
        self.assertEqual(self.pilot.read_text(),'immutable pilot bytes')
        request=seeds.read(self.root/result['certification_requests_path'])['requests'][0]
        self.assertEqual(request['kind'],'certify');self.assertEqual(request['suggested_allocation_cpu_seconds'],15)
        self.assertEqual(seeds.read(self.manifest)['entries'][0]['origin'],seeds.ORIGIN)
    def test_stronger_only_and_unselected_entry_preserved(self):
        second=self.root/'second';inst2=dict(self.instance,id='cci-2',n=2);w2=copy.deepcopy(self.w);w2['n']=2;w2['container']['radius']='3';w2['objects']=[{'x':'-1','y':'0','r':'1'},{'x':'1','y':'0','r':'1'}]
        self.make_dossier(second,inst2,w2);self.catalog.write_text(json.dumps(self.instance)+'\n'+json.dumps(inst2)+'\n');self.update_index([self.folder,second])
        with patch.object(seeds,'convert_source',side_effect=self.converter):seeds.apply_plan(self.plan([second]))
        untouched=seeds.read(self.manifest)['entries'][0]
        with patch.object(seeds,'convert_source',side_effect=self.converter):seeds.apply_plan(self.plan())
        old=next(e for e in seeds.read(self.manifest)['entries'] if e['instance_id']=='cci-1');all_files={str(p):p.read_bytes() for p in self.root.glob('*-*.json')}
        w=copy.deepcopy(self.w);w['container']['radius']='3/2';self.make_dossier(self.folder,self.instance,w);self.update_index([self.folder])
        with patch.object(seeds,'convert_source',side_effect=self.converter):result=seeds.apply_plan(self.plan())
        self.assertEqual(next(e for e in seeds.read(self.manifest)['entries'] if e['instance_id']=='cci-2'),untouched)
        new=next(e for e in seeds.read(self.manifest)['entries'] if e['instance_id']=='cci-1');self.assertEqual(new['superseded_seed_state_path'],old['seed_state_path'])
        for p,b in all_files.items():self.assertEqual(Path(p).read_bytes(),b)
        w['container']['radius']='7/4';self.make_dossier(self.folder,self.instance,w);self.update_index([self.folder])
        raw=self.manifest.read_bytes()
        with patch.object(seeds,'convert_source',side_effect=AssertionError('Must not convert weaker source')):
            self.assertEqual(seeds.apply_plan(self.plan())['status'],'no_change')
        self.assertEqual(self.manifest.read_bytes(),raw)
    def test_reject_identity_corruption(self):
        for filename,key,value in [('certificate.json','instance_sha256','wrong'),('certificate.json','objective','9'),
                  ('assessment.json','category','B'),('assessment.json','witness_sha256','wrong'),('assessment.json','source_audit_sha256','wrong')]:
            p=self.folder/filename;original=p.read_bytes();d=json.loads(original);d[key]=value;p.write_bytes(seeds.encoded(d))
            with self.assertRaises(ValueError):self.plan()
            p.write_bytes(original)
    def test_record_index_and_canonical_binding(self):
        data=seeds.read(self.index);data['records'][0]['folder']='other';self.index.write_bytes(seeds.encoded(data))
        with self.assertRaises(ValueError):self.plan()
        self.update_index([self.folder]);other=copy.deepcopy(self.instance);other['radii_mode']='prescribed';self.catalog.write_text(json.dumps(other)+'\n')
        with self.assertRaises(ValueError):self.plan()
    def test_concurrent_manifest_or_source_change_aborts(self):
        plan=self.plan();m=seeds.read(self.manifest);m['outside_change']=True;self.manifest.write_bytes(seeds.encoded(m))
        with self.assertRaises(ValueError):seeds.apply_plan(plan)
        plan=self.plan();p=self.folder/'assessment.json';d=seeds.read(p);d['note']='new';p.write_bytes(seeds.encoded(d))
        with self.assertRaises(ValueError):seeds.apply_plan(plan)
    def test_batch_prevalidation_and_duplicate_rejection(self):
        with self.assertRaises(ValueError):self.plan([self.folder,self.folder])
        self.pilot.write_text('changed')
        with self.assertRaises(ValueError):self.plan()
    def test_durable_paths_survive_project_relocation(self):
        with patch.object(seeds,'convert_source',side_effect=self.converter):receipt=seeds.apply_plan(self.plan())
        with tempfile.TemporaryDirectory() as d:
            moved=Path(d)/'relocated';shutil.copytree(self.root,moved)
            manifest=seeds.read(moved/'manifest.json');seeds.immutable_files(moved,manifest)
            entry=manifest['entries'][0]
            for key,path in entry.items():
                if key.endswith('_path'):
                    self.assertFalse(Path(path).is_absolute(),key);self.assertTrue((moved/path).exists(),key)
            for h in manifest['manifest_history']:
                path=h['previous_manifest_path'];self.assertFalse(Path(path).is_absolute());self.assertTrue((moved/path).exists())
            request_path=receipt['certification_requests_path'];self.assertFalse(Path(request_path).is_absolute())
            requests=seeds.read(moved/request_path)['requests']
            for r in requests:
                for key in ('witness_path','seed_state_path'):
                    self.assertFalse(Path(r[key]).is_absolute());self.assertTrue((moved/r[key]).exists())
    def test_queue_is_idempotent_and_has_immutable_proof_inputs(self):
        from packing_engine import budget
        from packing_engine.certified_seed_conversion_queue_v1 import queue_requests
        with patch.object(seeds,'convert_source',side_effect=self.converter):receipt=seeds.apply_plan(self.plan())
        rp=self.root/'receipt.json';rp.write_bytes(seeds.encoded(receipt))
        db=budget.initialize(self.root/'queue.sqlite3');db.close()
        a=queue_requests(rp,root=self.root,database='queue.sqlite3');b=queue_requests(rp,root=self.root,database='queue.sqlite3')
        self.assertEqual(a['newly_queued'],1);self.assertEqual(b['newly_queued'],0);self.assertEqual(a['jobs'],b['jobs'])
        db=budget.connect(self.root/'queue.sqlite3');job=db.execute('SELECT * FROM jobs').fetchone();db.close()
        self.assertEqual(job['kind'],'certify');self.assertEqual(job['pool'],'certification');self.assertEqual(job['allocation'],15)
        payload=json.loads(job['instance_payload']);self.assertFalse(Path(payload['witness_path']).is_absolute())
        self.assertNotIn('results/certified/',payload['witness_path'])
    def test_content_addressed_collision_refuses_overwrite(self):
        path,digest=seeds.preserve(self.root,b'content','test');Path(path).write_bytes(b'corrupt')
        with self.assertRaises(ValueError):seeds.preserve(self.root,b'content','test')

if __name__=='__main__':unittest.main()
