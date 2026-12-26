"""Queue explicit converted-seed proof requests on the existing SQLite scheduler."""
import json,time
from pathlib import Path
from . import budget
from .certified_circle_seeds_v2 import read,sha,canonical,encoded,file_sha,require,resolve


def unchanged_write(path,raw):
    path.parent.mkdir(parents=True,exist_ok=True)
    try:
        with path.open('xb') as f:f.write(raw)
    except FileExistsError:require(path.read_bytes()==raw,'Existing immutable proof input differs')


def queue_requests(receipt_path,*,root='.',database='results/queue.sqlite3'):
    started=time.process_time();root=Path(root).resolve();receipt=read(resolve(root,receipt_path))
    request_file=resolve(root,receipt['certification_requests_path'])
    require(file_sha(request_file)==receipt['certification_requests_sha256'],'Request file hash mismatch')
    request_raw=request_file.read_bytes();bundle=json.loads(request_raw);prepared=[]
    require(bundle['manifest_sha256']==receipt['manifest_sha256'],'Request/manifest receipt mismatch')
    for request in bundle['requests']:
        source=resolve(root,request['witness_path']);raw=source.read_bytes();w=json.loads(raw);inst=request['canonical_instance']
        require(sha(raw)==request['witness_file_sha256'] and canonical(w)==request['canonical_witness_sha256'],'Converted witness identity mismatch')
        require(inst['id']==request['instance_id'] and inst['n']==w['n'],'Canonical instance mismatch')
        identity=canonical({'witness':canonical(w),'instance':canonical(inst)})
        ident='certified-seed-v2-'+inst['id']+'-'+identity[:20]
        folder=Path('results/seed_conversion_certificates/v2')/(inst['id']+'-'+identity[:20])
        unchanged_write(root/folder/'witness.json',raw);unchanged_write(root/folder/'instance.json',encoded(inst));unchanged_write(root/folder/'request.json',encoded(request))
        payload={'id':ident,'canonical_instance':inst,'witness_path':str(folder/'witness.json'),
                 'seed_conversion_provenance':{'request_file':str(request_file.relative_to(root)),'request_file_sha256':sha(request_raw),
                                               'source_exact_objective':request['source_exact_objective'],'not_a_search_gain':True}}
        key=sha((ident+':certify').encode())[:24];seed=int(sha((key+':seed').encode())[:8],16)
        prepared.append({'job_id':key,'instance_id':ident,'canonical_instance_id':inst['id'],'payload':payload,'folder':str(folder),'seed':seed})
    require(len({p['job_id'] for p in prepared})==len(prepared),'Duplicate conversion request')
    db=budget.connect(resolve(root,database));new=[]
    try:
        with budget.transaction(db):
            for item in prepared:
                key=item['job_id'];payload=json.dumps(item['payload']);old=db.execute('SELECT * FROM jobs WHERE id=?',(key,)).fetchone()
                if old:
                    require(old['kind']=='certify' and old['pool']=='certification' and old['allocation']==15 and json.loads(old['instance_payload'])==item['payload'],'Existing job collision')
                    continue
                old_instance=db.execute('SELECT payload FROM instances WHERE id=?',(item['instance_id'],)).fetchone()
                if old_instance:require(json.loads(old_instance['payload'])==item['payload'],'Existing instance collision')
                else:db.execute('INSERT INTO instances VALUES (?,?)',(item['instance_id'],payload))
                db.execute('INSERT INTO jobs(id,instance_id,round,seed,allocation,pool,kind,created,instance_payload) VALUES (?,?,?,?,?,?,?,?,?)',
                           (key,item['instance_id'],-4,item['seed'],15,'certification','certify',time.time(),payload));new.append(key)
            if new:db.execute('INSERT INTO events VALUES (?,?,?)',(time.time(),'certified_seed_v2_conversion_proofs_queued',json.dumps({'job_ids':new,'allocation_each':15,'request_sha256':sha(request_raw)})))
    finally:db.close()
    require(request_file.read_bytes()==request_raw,'Original request bytes changed')
    return {'newly_queued':len(new),'jobs':[{k:v for k,v in p.items() if k!='payload'} for p in prepared],
            'certification_allocation_cpu_seconds':15*len(prepared),'process_cpu_seconds':time.process_time()-started,
            'request_bytes_preserved':True,'pool_started':False,'live_checkpoints_modified':False}
