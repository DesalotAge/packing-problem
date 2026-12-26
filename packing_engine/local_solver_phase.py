"""Isolated, bounded local-solver experiments; never touches the old campaign DB."""
from __future__ import annotations
import copy,hashlib,importlib.util,json,math,os,random,resource,sys,time,traceback
from pathlib import Path
from fractions import Fraction
from . import budget,scheduler
ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT/'results/local_solver_phase'
DB=BASE/'queue.sqlite3'
REPORT=ROOT/'reports/local_solver_phase'
OPERATORS=['linear_polish','compression','linear_polish','contact_mutation','boundary_rearrangement','perturb_polish','anneal','remove_reinsert']
def read(p):return json.loads(Path(p).read_text())
def save(p,v):scheduler.atomic_json(p,v)
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def digest(v):return hashlib.sha256(json.dumps(v,sort_keys=True,separators=(',',':')).encode()).hexdigest()
def ident(v):return hashlib.sha256(v.encode()).hexdigest()[:24]
def load_integer():
    p=ROOT/'packing_engine/independent_circle_checker.py'
    import types
    m=types.ModuleType('phase_unchanged_integer');m.__file__=str(p);exec(compile(p.read_bytes(),str(p),'exec'),m.__dict__);return m,p

def initialize():
    BASE.mkdir(parents=True,exist_ok=True);REPORT.mkdir(parents=True,exist_ok=True)
    db=budget.initialize(DB,36000,6000,1200)
    if not (BASE/'directive.json').exists():
        with budget.transaction(db):
            db.execute("UPDATE pools SET charged=charged+300 WHERE name='admin'")
            db.execute('INSERT INTO events VALUES(?,?,?)',(time.time(),'prepaid_setup_allowance',json.dumps({'cpu_seconds':300,'scope':'lead setup/tests and three agents up to30CPU seconds each; conservative prepaid, not measured consumption'})))
        save(BASE/'directive.json',{'authorization':'User requested a new focused equal-circle local-solver phase after completed two-round campaign. Old campaign remains sealed.','created_unix':time.time(),'pilot_limit_cpu':43200,'phase_limit_cpu':86400,'pilot_closed':False,'phase_closed':False,'families':['equal unit circles in circle'],'workers':max(1,(os.cpu_count() or 2)-1),'operators':OPERATORS,'no_new_global_search_or_other_families':True})
        save(BASE/'prior_archive_binding.json',{'manifest_path':'results/final_repository_manifest.json','sha256':sha(ROOT/'results/final_repository_manifest.json'),'prior_directive_sha256':sha(ROOT/'results/final_checkpoint_directive.json')})
    total=db.execute('SELECT sum(limit_cpu) FROM pools').fetchone()[0]
    assert total<=86400 and (read(BASE/'directive.json')['pilot_closed'] or total<=43200)
    print(json.dumps(budget.status(db)));db.close()

def enqueue_raw(db,jobs):
    directive=read(BASE/'directive.json')
    if directive['phase_closed']:raise RuntimeError('Phase sealed')
    with budget.transaction(db):
        for j in jobs:
            payload=json.dumps(j['payload']);db.execute('INSERT OR IGNORE INTO instances VALUES(?,?)',(j['payload']['id'],payload))
            db.execute('INSERT OR IGNORE INTO jobs(id,instance_id,round,seed,allocation,pool,kind,created,instance_payload) VALUES(?,?,?,?,?,?,?,?,?)',(j['job_id'],j['payload']['id'],j['round'],j['seed'],j['allocation'],j['pool'],j['kind'],time.time(),payload))

def prepare(ids):
    if read(BASE/'directive.json')['pilot_closed']:raise RuntimeError('Pilot sealed')
    idx={x['canonical_id']:x for x in read(ROOT/'reports/final_verified_records.json')['records']};jobs=[]
    for name in ids:
        rec=idx[name];assert rec['family']=='circles_in_circle'
        folder=BASE/'inputs'/name;folder.mkdir(parents=True,exist_ok=True)
        witness=read(ROOT/'results/final_catalog'/name/'best_certified_witness.json');assert digest(witness)==rec['witness_sha256']
        canonical=read(ROOT/rec['folder']/'instance.json')
        cert=next(read(ROOT/p) for p in rec['certificate_paths'] if read(ROOT/p).get('valid') and read(ROOT/p).get('witness_sha256')==digest(witness) and read(ROOT/p).get('canonical_binding_valid'))
        for filename,value in [('source_witness.json',witness),('instance.json',canonical),('source_certificate.json',cert),('source_index.json',rec)]:
            dest=folder/filename
            if dest.exists():assert read(dest)==value
            else:save(dest,value)
        payload={'id':'prepare-'+name,'case_id':name,'input_dir':str(folder)}
        jobs.append({'job_id':ident(payload['id']),'payload':payload,'round':0,'seed':0,'allocation':30,'pool':'certification','kind':'phase_prepare'})
    db=budget.connect(DB);enqueue_raw(db,jobs);db.close();print(json.dumps({'prepare_cases':ids,'allocated_cpu':30*len(ids)}))

def worker(db_path,job,root):
    os.setsid();cap=max(1,math.floor(job['allocation'])-1);resource.setrlimit(resource.RLIMIT_CPU,(max(1,cap-1),cap))
    def deny(event,args):
        if event in ('os.fork','os.forkpty','os.posix_spawn','os.system','subprocess.Popen'):raise RuntimeError('Unbudgeted subprocess forbidden')
    sys.addaudithook(deny)
    db=budget.connect(db_path);import psutil
    budget.heartbeat(db,job['attempt_id'],time.process_time(),os.getpid(),psutil.Process().create_time())
    output=Path(root)/'results/attempt_payloads'/f"{job['attempt_id']}.json";last=[0.]
    def progress(value=None):
        cpu=time.process_time()
        if cpu-last[0]>.5:budget.heartbeat(db,job['attempt_id'],cpu);last[0]=cpu
    try:
        p=job['instance']
        for filename,expected_hash in p.get('execution_code_sha256',{}).items():
            assert sha(ROOT/filename)==expected_hash,'Planned execution code changed: '+filename
        if job['kind']=='phase_prepare':
            import numpy as np
            from . import search
            from .verify import verify_instance
            folder=Path(p['input_dir']);w=read(folder/'source_witness.json');inst=read(folder/'instance.json')
            points=np.array([[float(Fraction(o['x'])),float(Fraction(o['y']))] for o in w['objects']]);radii=np.ones(len(points))
            points,size=search._feasible(points,radii,'circles_in_circle');converted=search._witness(points,radii,size,'circles_in_circle',['1']*len(points))
            primary=verify_instance(converted,inst);checker,checker_path=load_integer();independent=checker.check(converted,expected_n=len(points))
            assert primary['valid'] and primary['canonical_binding_valid'] and independent['valid']
            state={'instance_id':inst['id'],'seed':-1,'iteration':0,'best_points':points.tolist(),'best_size':size,'objective':size,'witness':converted,'history':[],'operators':{},'total_search_cpu_seconds':0}
            save(folder/'converted_start.json',state);save(folder/'converted_start_certificate.json',primary);save(folder/'converted_start_integer.json',independent)
            result={'case_id':inst['id'],'valid':True,'source_radius_exact':w['container']['radius'],'converted_radius_exact':converted['container']['radius'],'conversion_overhead_exact':str(Fraction(converted['container']['radius'])-Fraction(w['container']['radius'])),'converted_witness_sha256':digest(converted),'integer_checker_sha256':sha(checker_path)}
            save(folder/'preparation.json',result)
        elif job['kind']=='phase_certify':
            from .local_phase_verify import verify_case
            folder=Path(p['input_dir']);candidate=read(p['witness_path']);assert digest(candidate)==p['expected_candidate_sha256'],'Candidate witness changed before certification';_,checker_path=load_integer()
            result=verify_case(read(folder/'instance.json'),candidate,read(folder/'source_witness.json'),read(folder/'source_certificate.json'),read(folder/'converted_start.json')['witness'],read(folder/'converted_start_certificate.json'),converted_start_integer_certificate=read(folder/'converted_start_integer.json'),expected_actual_start_sha256=p.get('actual_start_witness_sha256'),integer_checker_path=str(checker_path))
            if p.get('target_exact') is not None:result['target_check']={'target_exact':p['target_exact'],'proved_hit':bool(result['valid'] and Fraction(candidate['container']['radius'])<=Fraction(p['target_exact']))}
            save(p['certificate_output'],result)
        else:
            from .local_solver_v2 import run_local_solver
            cp=Path(root)/'results/checkpoints'/f"{job['instance_id']}.json"
            assert sha(cp)==p['initial_checkpoint_sha256'],'Initial checkpoint changed before fresh run'
            actual_start=[None];target_hits={};start_cpu=time.process_time()
            def record_progress(value):
                if actual_start[0] is None:
                    actual_start[0]=digest(value['witness'])
                    assert actual_start[0]==p['converted_start_witness_sha256'],'Actual start not the certified paired start'
                value['actual_start_witness_sha256']=actual_start[0]
                for hit in value.get('local_solver_v2',{}).get('target_hits',{}).values():
                    if 'process_cpu_seconds' not in hit:hit['process_cpu_seconds']=time.process_time()
                if p['local_solver_arm']=='original_baseline':
                    radius=Fraction(value['witness']['container']['radius'])
                    for index,target in enumerate(p['local_solver_targets']):
                        if target in target_hits or radius>Fraction(target):continue
                        hit=cp.parent/(cp.stem+f'.target-{job["seed"]}-{index}.json');save(hit,value['witness'])
                        target_hits[target]={'witness_path':str(hit),'witness_sha256':digest(value['witness']),'target_exact':target,'candidate_bound_exact':str(radius),'invocation_cpu_seconds':time.process_time()-start_cpu,'process_cpu_seconds':time.process_time(),'total_search_cpu_seconds':value.get('total_search_cpu_seconds'),'iteration':value.get('iteration'),'status':'pending independent geometry verification'}
                    value['phase_target_hits']=target_hits
                progress(value)
            remaining=max(.05,job['allocation']-time.process_time()-4)
            if p['local_solver_arm']=='original_baseline':
                from .lp_backtracking_v1 import run_backtracking
                result=run_backtracking(p,job['seed'],remaining,str(cp),record_progress)
            else:result=run_local_solver(p,job['seed'],remaining,str(cp),record_progress)
        save(output,{'result':result,'cpu':time.process_time(),'error':None})
    except BaseException:save(output,{'result':None,'cpu':time.process_time(),'error':traceback.format_exc()})
    finally:db.close()

def queue(stage,cases,arms,seeds,allocation):
    directive=read(BASE/'directive.json');path=BASE/'plans'/f'{stage}.json'
    if path.exists():raise RuntimeError('Immutable stage already exists')
    db=budget.connect(DB);jobs=[]
    for name in cases:
        folder=BASE/'inputs'/name;state=read(folder/'converted_start.json');prep=read(folder/'preparation.json');assert prep['valid']
        canonical=read(folder/'instance.json');source=Fraction(prep['source_radius_exact'])
        for replica in range(seeds):
            seed=int(ident(stage+':'+name+':paired:'+str(replica))[:8],16)
            for arm in arms:
                name_job=f'{stage}-{name}-{arm}-r{replica}'
                payload=copy.deepcopy(canonical);payload.update({'id':name_job,'case_id':name,'local_solver_arm':arm,'search_method':'local-solver-v2','search_operators':OPERATORS,'initial_witness':state['witness'],'local_solver_targets':[str(source),str(source*(1-Fraction(1,10**10))),str(source*(1-Fraction(1,10**8)))]})
                cp=copy.deepcopy(state);cp.update(instance_id=name_job,seed=-1,iteration=0);cp_path=BASE/'results/checkpoints'/f'{name_job}.json';assert not cp_path.exists();save(cp_path,cp)
                payload['initial_checkpoint_sha256']=sha(cp_path);payload['converted_start_witness_sha256']=prep['converted_witness_sha256']
                jobs.append({'job_id':ident(name_job),'payload':payload,'round':1,'seed':seed,'allocation':allocation,'pool':'search','kind':'phase_search','case_id':name,'arm':arm,'replica':replica,'input_dir':str(folder),'checkpoint':str(cp_path),'initial_checkpoint_sha256':sha(cp_path),'source_radius_exact':str(source),'converted_radius_exact':prep['converted_radius_exact']})
    order_seed=int(ident(stage+':submission-order')[:8],16);random.Random(order_seed).shuffle(jobs)
    plan={'job_order_seed':order_seed,'stage':stage,'created_unix':time.time(),'period':'post_pilot' if directive['pilot_closed'] else 'pilot','cases':cases,'arms':arms,'replicas':seeds,'allocation_each':allocation,'search_allocation':len(jobs)*allocation,'jobs':jobs,'fixed_operator_schedule':OPERATORS,'code_sha256':{str(p.relative_to(ROOT)):sha(p) for p in [ROOT/'packing_engine/search.py',ROOT/'packing_engine/lp_backtracking_v1.py',ROOT/'packing_engine/local_solver_v2.py',ROOT/'packing_engine/geometry.py',ROOT/'packing_engine/scheduler.py',ROOT/'packing_engine/budget.py',Path(__file__)]},'comparison':'Identical exact-source and certified converted starts; paired seeds; equal hard CPU allocations including startup/instrumentation/checkpointing. No adoption based on tuning alone.'}
    for job in jobs:job['payload']['execution_code_sha256']=dict(plan['code_sha256'])
    plan['code_snapshots']={}
    for original,digest_value in plan['code_sha256'].items():
        frozen=BASE/'code_snapshots'/digest_value/Path(original).name;frozen.parent.mkdir(parents=True,exist_ok=True)
        if not frozen.exists():frozen.write_bytes((ROOT/original).read_bytes())
        assert sha(frozen)==digest_value
        plan['code_snapshots'][original]=str(frozen.relative_to(ROOT))
    save(path,plan);enqueue_raw(db,jobs);db.close();print(json.dumps({'stage':stage,'jobs':len(jobs),'search_allocation_cpu':len(jobs)*allocation}))

def certificates(stage):
    plan=read(BASE/'plans'/f'{stage}.json');db=budget.connect(DB);jobs=[]
    for j in plan['jobs']:
        a=db.execute("SELECT result FROM attempts WHERE job_id=? AND status='completed' ORDER BY finished DESC LIMIT 1",(j['job_id'],)).fetchone()
        if not a:continue
        result=json.loads(a['result']);folder=BASE/'runs'/j['payload']['id'];folder.mkdir(parents=True,exist_ok=True)
        save(folder/'search_result.json',result);save(folder/'witness.json',result['witness'])
        requests=[('endpoint',folder/'witness.json',None)]
        primary_target=str(Fraction(j['source_radius_exact'])*(1-Fraction(1,10**10)))
        hits=result.get('local_solver_v2',{}).get('target_hits',result.get('phase_target_hits',{}))
        if primary_target in hits:requests.append(('primary_target',Path(hits[primary_target]['witness_path']),primary_target))
        seen={};manifest=[]
        for label,path,target in requests:
            w=read(path);wh=digest(w)
            if wh in seen:
                manifest.append({'label':label,'target_exact':target,'witness_sha256':wh,**seen[wh],'proof_reused':True});continue
            aid=ident(j['job_id']+':cert:'+label);dest=folder/('certificate.json' if label=='endpoint' else 'primary_target_certificate.json')
            reference={'job_id':aid,'certificate_path':str(dest)};seen[wh]=reference
            manifest.append({'label':label,'target_exact':target,'witness_sha256':wh,**reference,'proof_reused':False})
            if db.execute('SELECT 1 FROM jobs WHERE id=?',(aid,)).fetchone():continue
            payload={'id':j['payload']['id']+'-cert-'+label,'case_id':j['case_id'],'input_dir':j['input_dir'],'witness_path':str(path),'certificate_output':str(dest),'actual_start_witness_sha256':result.get('actual_start_witness_sha256'),'target_exact':target,'expected_candidate_sha256':wh}
            jobs.append({'job_id':aid,'payload':payload,'round':2,'seed':j['seed'],'allocation':16,'pool':'certification','kind':'phase_certify'})
        save(folder/'verification_requests.json',manifest)
    enqueue_raw(db,jobs);db.close();print(json.dumps({'new_certificates':len(jobs),'allocation':16*len(jobs)}))

def run(workers=None):
    if read(BASE/'directive.json')['phase_closed']:raise RuntimeError('Phase sealed')
    scheduler.worker=worker
    original=budget.settle
    def settle(*args,**kwargs):
        # Failed/abandoned runs are preserved, never quietly given extra research CPU.
        kwargs['retry']=False;kwargs['stopped']=False;return original(*args,**kwargs)
    budget.settle=settle
    scheduler.run(DB,BASE,workers=workers,stop_file=BASE/'STOP',poll_seconds=.5,report_seconds=300)

def status():
    db=budget.connect(DB);print(json.dumps(budget.status(db),indent=2));db.close()

def main():
    import argparse
    p=argparse.ArgumentParser();p.add_argument('command',choices=['init','prepare','queue','run','certify','status']);p.add_argument('--cases',nargs='+');p.add_argument('--arms',nargs='+',default=['baseline']);p.add_argument('--stage');p.add_argument('--seeds',type=int,default=2);p.add_argument('--allocation',type=float,default=60);p.add_argument('--workers',type=int)
    a=p.parse_args()
    if a.command=='init':initialize()
    elif a.command=='prepare':prepare(a.cases)
    elif a.command=='queue':queue(a.stage,a.cases,a.arms,a.seeds,a.allocation)
    elif a.command=='run':run(a.workers)
    elif a.command=='certify':certificates(a.stage)
    else:status()
if __name__=='__main__':main()
