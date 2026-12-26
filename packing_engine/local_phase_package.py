"""Portable local-phase run dossiers. Packaging never runs search or geometry."""
from __future__ import annotations
import argparse,copy,hashlib,json,sqlite3,time
from pathlib import Path
from .local_phase_verify import (bind_primary,bind_integer,canonical_sha,PRIMARY_SHA256,INTEGER_SHA256,DEFAULT_INTEGER)
ROOT=Path(__file__).resolve().parents[1]
REQUIRED=('search.py','geometry.py','lp_backtracking_v1.py','local_solver_v2.py')
def read(path):return json.loads(Path(path).read_text())
def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def write(path,value):
    path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(value,indent=2,sort_keys=True)+'\n')
def reconstruct_start(state,job):
    state=copy.deepcopy(state);state.update(instance_id=job['payload']['id'],seed=-1,iteration=0)
    raw=(json.dumps(state,indent=2,sort_keys=True)+'\n').encode()
    if hashlib.sha256(raw).hexdigest()!=job['initial_checkpoint_sha256']:raise ValueError('Reconstructed launch checkpoint hash mismatch')
    return raw

def build(plan_path,job_id,output,*,project=ROOT):
    started=time.process_time();project=Path(project);plan_path=Path(plan_path);plan=read(plan_path)
    job=next(j for j in plan['jobs'] if j['job_id']==job_id)
    output=Path(output)
    if output.exists():raise FileExistsError('Bundle output must not exist')
    inputs=Path(job['input_dir']);phase=plan_path.parent.parent;run=phase/'runs'/job['payload']['id']
    instance=read(inputs/'instance.json');source=read(inputs/'source_witness.json');state=read(inputs/'converted_start.json')
    endpoint=read(run/'witness.json');proof=read(run/'certificate.json');result=read(run/'search_result.json')
    bind_primary(source,read(inputs/'source_certificate.json'),instance)
    bind_primary(state['witness'],read(inputs/'converted_start_certificate.json'),instance)
    bind_integer(state['witness'],read(inputs/'converted_start_integer.json'),instance)
    bind_primary(endpoint,proof['primary'],instance);bind_integer(endpoint,proof['independent_integer'],instance)
    if not proof.get('valid') or not proof.get('algorithm_scoring_eligible'):raise ValueError('Endpoint is not eligible and dual-certified')
    if proof.get('checker_sha256')!={'primary':PRIMARY_SHA256,'independent_integer':INTEGER_SHA256}:raise ValueError('Endpoint checker provenance mismatch')
    identities={'candidate_witness_sha256':canonical_sha(endpoint),'source_witness_sha256':canonical_sha(source),'converted_start_witness_sha256':canonical_sha(state['witness'])}
    if any(proof.get(k)!=v for k,v in identities.items()):raise ValueError('Endpoint/source/start proof identity mismatch')
    if result.get('actual_start_witness_sha256')!=identities['converted_start_witness_sha256'] or canonical_sha(result['witness'])!=identities['candidate_witness_sha256']:raise ValueError('Search result identity mismatch')
    checkpoint=reconstruct_start(state,job);copies={}
    for name in REQUIRED:
        key='packing_engine/'+name
        if key not in plan['code_snapshots'] or key not in plan['code_sha256']:raise ValueError('Missing frozen numerical module: '+key)
        p=project/plan['code_snapshots'][key]
        if sha(p)!=plan['code_sha256'][key]:raise ValueError('Frozen module hash mismatch: '+key)
        copies['code/packing_engine/'+name]=p
    primary=project/'packing_engine/verify.py';integer=project/DEFAULT_INTEGER.relative_to(ROOT)
    if sha(primary)!=PRIMARY_SHA256 or sha(integer)!=INTEGER_SHA256:raise ValueError('Unchanged checker hash mismatch')
    copies.update({'checkers/primary.py':primary,'checkers/integer.py':integer,'code/packing_engine/local_phase_verify.py':Path(__file__).with_name('local_phase_verify.py')})
    for p in inputs.glob('*.json'):copies['inputs/'+p.name]=p
    for name in ('witness.json','certificate.json','search_result.json','verification_requests.json'):
        copies['saved/'+name]=run/name
    # Target witnesses and proofs are addressed by portable relative paths.
    request_manifest=[]
    for request in read(run/'verification_requests.json'):
        cp=Path(request['certificate_path']);dest='saved/'+cp.name;copies[dest]=cp
        item={**request,'certificate_path':dest}
        if request['label']!='endpoint':
            hits=result.get('local_solver_v2',{}).get('target_hits',result.get('phase_target_hits',{}));hit=hits.get(request['target_exact'])
            if hit:
                wp=Path(hit['witness_path'])
                if canonical_sha(read(wp))!=request['witness_sha256']:raise ValueError('Target witness identity mismatch')
                wd='saved/target-'+request['label']+'.json';copies[wd]=wp;item['witness_path']=wd
        else:item['witness_path']='saved/witness.json'
        target_proof=read(cp)
        if not target_proof.get('valid') or target_proof.get('candidate_witness_sha256')!=request['witness_sha256']:raise ValueError('Requested proof is missing or binds another witness')
        request_manifest.append(item)
    receipts=[]
    db=sqlite3.connect(f'file:{phase/"queue.sqlite3"}?mode=ro',uri=True);db.row_factory=sqlite3.Row
    for jid in {job_id}|{r['job_id'] for r in request_manifest}:
        receipts.extend(dict(x) for x in db.execute('SELECT id,job_id,status,measured_cpu,charged_cpu,started,finished FROM attempts WHERE job_id=?',(jid,)))
    db.close()
    # Validate all inputs before creating the destination.
    data={dest:p.read_bytes() for dest,p in copies.items()}
    output.mkdir(parents=True)
    for dest,raw in data.items():p=output/dest;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(raw)
    (output/'code/packing_engine/__init__.py').write_text('')
    (output/'initial_checkpoint.json').write_bytes(checkpoint)
    write(output/'original_plan.json',plan);write(output/'original_job.json',job)
    payload=copy.deepcopy(job['payload'])
    for k in ('coordinates_path','seed_path','input_dir','checkpoint'):payload.pop(k,None)
    write(output/'replay_job.json',{'payload':payload,'seed':job['seed'],'allocation':job['allocation'],'initial_checkpoint_sha256':job['initial_checkpoint_sha256'],'converted_start_witness_sha256':identities['converted_start_witness_sha256']})
    write(output/'saved/verification_requests.json',request_manifest);write(output/'cpu_receipts.json',receipts)
    import importlib.metadata,platform
    versions={}
    for name in ('numpy','scipy'):
        try:versions[name]=importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:versions[name]=None
    write(output/'packaging_environment.json',{'python':platform.python_version(),'platform':platform.platform(),'libraries':versions,'scope':'Environment at packaging; not an assertion of historical launch environment'})
    (output/'reproduce_search.py').write_text(REPLAY)
    (output/'check_saved.py').write_text(CHECK)
    (output/'README.md').write_text(README.format(allocation=job['allocation'],job=job_id))
    manifest={'version':1,'created_unix':time.time(),'job_id':job_id,'identity':identities,'plan_sha256':sha(plan_path),'checkers':{'primary':PRIMARY_SHA256,'integer':INTEGER_SHA256},'geometry_recomputed_during_packaging':False,'numerical_search_during_packaging':False,'cpu_seconds':time.process_time()-started,'files':{str(p.relative_to(output)):sha(p) for p in sorted(output.rglob('*')) if p.is_file()}}
    write(output/'manifest.json',manifest);return manifest

COMMON='''import argparse,hashlib,json,os,sys,time,types\nfrom pathlib import Path\nBASE=Path(__file__).resolve().parent\nsys.dont_write_bytecode=True\ndef read(p):return json.loads(Path(p).read_text())\ndef digest(v):return hashlib.sha256(json.dumps(v,sort_keys=True,separators=(',',':')).encode()).hexdigest()\ndef validate():\n    m=read(BASE/'manifest.json')\n    for name,h in m['files'].items():\n        if hashlib.sha256((BASE/name).read_bytes()).hexdigest()!=h:raise ValueError('Bundle file changed: '+name)\n    return m\ndef save(p,v):p.write_text(json.dumps(v,indent=2,sort_keys=True)+'\\n')\n'''
REPLAY=COMMON+'''# Every replay is a NEW numerical experiment, separate from saved proofs.
import math,resource
p=argparse.ArgumentParser();p.add_argument('--output',required=True);p.add_argument('--preflight-only',action='store_true');a=p.parse_args()
job=read(BASE/'replay_job.json');allocation=float(job['allocation']);cap=max(1,math.floor(allocation)-1)
oldsoft,oldhard=resource.getrlimit(resource.RLIMIT_CPU)
hard=cap if oldhard==resource.RLIM_INFINITY else min(cap,oldhard)
soft=min(max(1,cap-1),hard)
if oldsoft!=resource.RLIM_INFINITY:soft=min(soft,oldsoft)
resource.setrlimit(resource.RLIMIT_CPU,(soft,hard))
for key in ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','NUMEXPR_NUM_THREADS','VECLIB_MAXIMUM_THREADS','BLIS_NUM_THREADS'):os.environ[key]='1'
def deny(event,args):
    if event in ('os.fork','os.forkpty','os.posix_spawn','os.system','subprocess.Popen'):raise RuntimeError('Unbudgeted subprocess forbidden')
sys.addaudithook(deny)
validate();dest=Path(a.output).resolve()
if dest.exists() or dest==BASE or BASE in dest.parents:raise ValueError('Use a new output directory outside the immutable bundle')
state=read(BASE/'inputs/converted_start.json');state.update(instance_id=job['payload']['id'],seed=-1,iteration=0)
raw=(json.dumps(state,indent=2,sort_keys=True)+'\\n').encode()
assert hashlib.sha256(raw).hexdigest()==job['initial_checkpoint_sha256']
if a.preflight_only:print(json.dumps({'preflight_valid':True,'numerical_search_run':False}));sys.exit(0)
dest.mkdir(parents=True);cp=dest/'checkpoint.json';cp.write_bytes(raw)
sys.path.insert(0,str(BASE/'code'))
from packing_engine.local_solver_v2 import run_local_solver
from packing_engine.lp_backtracking_v1 import run_backtracking
actual=[None]
def progress(value):
    if actual[0] is None:
        actual[0]=digest(value['witness']);assert actual[0]==job['converted_start_witness_sha256']
    value['actual_start_witness_sha256']=actual[0]
remaining=min(allocation-4,soft-2)-time.process_time()
if remaining<=0:raise RuntimeError('No CPU remains after startup')
solver=run_backtracking if job['payload']['local_solver_arm']=='original_baseline' else run_local_solver
result=solver(job['payload'],job['seed'],remaining,str(cp),progress)
save(dest/'search_result.json',result);save(dest/'witness.json',result['witness'])
save(dest/'replay_receipt.json',{'measured_process_cpu_seconds':time.process_time(),'allocation':allocation,'actual_start_witness_sha256':actual[0],'geometry_verified':False,'saved_certificate_applies':False,'isolated_python':bool(sys.flags.isolated)})
'''
CHECK=COMMON+'''p=argparse.ArgumentParser();p.add_argument('--verify',action='store_true');p.add_argument('--witness',help='Optional NEW replay witness; saved proof does not apply to it');p.add_argument('--output',help='New result file outside the bundle');a=p.parse_args()
m=validate()
if not a.verify:print(json.dumps({'bundle_hashes_valid':True,'geometry_recomputed':False}));sys.exit(0)
if not a.output:raise ValueError('--verify requires --output for a new certificate file')
dest=Path(a.output).resolve()
if dest.exists() or dest==BASE or BASE in dest.parents:raise ValueError('Certificate output must be new and outside bundle')
sys.path.insert(0,str(BASE/'code'))
from packing_engine.local_phase_verify import verify_case
candidate=read(Path(a.witness)) if a.witness else read(BASE/'saved/witness.json')
result=verify_case(read(BASE/'inputs/instance.json'),candidate,read(BASE/'inputs/source_witness.json'),read(BASE/'inputs/source_certificate.json'),read(BASE/'inputs/converted_start.json')['witness'],read(BASE/'inputs/converted_start_certificate.json'),converted_start_integer_certificate=read(BASE/'inputs/converted_start_integer.json'),expected_actual_start_sha256=None if a.witness else m['identity']['converted_start_witness_sha256'],integer_checker_path=BASE/'checkers/integer.py',primary_checker_path=BASE/'checkers/primary.py')
save(dest,result)
if not result['valid']:sys.exit(1)
'''
README='''# Portable local-solver run {job}

The saved endpoint and its copied proofs are separate from every new numerical replay. Packaging performed only hash/schema checks. No novelty or global optimality is claimed.

Run from any directory with Python 3, NumPy and SciPy installed (the same versions/platform are preferable):

```sh
python3 -I /path/to/bundle/check_saved.py
python3 -I /path/to/bundle/check_saved.py --verify --output /new/path/saved-recheck.json
python3 -I /path/to/bundle/reproduce_search.py --preflight-only --output /new/path/replay
python3 -I /path/to/bundle/reproduce_search.py --output /new/path/replay
python3 -I /path/to/bundle/check_saved.py --verify --witness /new/path/replay/witness.json --output /new/path/replay-proof.json
```

The first command checks hashes only. Explicit `--verify` runs both unchanged exact checkers and needs a separate CPU allowance. The numerical command consumes up to the original {allocation} process CPU-second allocation, including startup, with one-thread settings, the original four-second finishing margin, and an inherited limit respected. It creates no child process. A new replay uses the frozen code and reconstructed launch checkpoint, but CPU deadlines, solver/library/platform behavior and instrumentation overhead can change its trajectory. Bit-identical output is not promised. The simplified replay omits scheduler DB heartbeats and target timing annotations; it preserves numerical method, seed, initial geometry and operator settings.

`cpu_receipts.json` contains original measured/charged search and proof attempt references; do not add controller aggregate measurements to these overlapping worker costs. Replays and rechecks are not covered by those historic charges. `original_plan.json` and `original_job.json` preserve historical path strings as provenance only; executable wrappers use bundle-relative inputs and code. `replay_job.json` and copied code fix settings. The saved source/start proofs are hash-bound and reused; new candidate geometry is verified anew. A replay certificate without a bound replay receipt deliberately does not qualify as an experiment-scoring proof.
'''

def main():
    p=argparse.ArgumentParser();p.add_argument('--plan',required=True);p.add_argument('--job-id',required=True);p.add_argument('--output',required=True);a=p.parse_args();m=build(a.plan,a.job_id,a.output);print(json.dumps({'job_id':m['job_id'],'files':len(m['files']),'cpu_seconds':m['cpu_seconds']}))
if __name__=='__main__':main()
