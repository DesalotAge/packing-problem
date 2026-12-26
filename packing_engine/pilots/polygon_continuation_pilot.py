"""Queue/collect a paired operator pilot on the existing live local scheduler.

Never starts a controller or numerical process. Original checkpoints and canonical
catalogue entries are immutable inputs. All jobs use the global SQLite ledger.
"""
from __future__ import annotations
import copy,hashlib,json,time
from fractions import Fraction
from pathlib import Path
from .. import budget
from ..scheduler import atomic_json

PILOT='polygon-continuation-v1'
ROOT=Path('results/pilots/polygon_continuation_v1')
PLAN=ROOT/'plan.json'
DATABASE=Path('results/queue.sqlite3')
CASES=['dom-in-cir-5','tri-in-cir-12','L-in-tri-5']
METHODS={
 'joint_baseline':{'search_method':'joint_angle_slsqp'},
 'unit_scale_control':{'search_method':'polygon-continuation-v1','continuation_scales':[1.,1.,1.,1.,1.]},
 'scale_continuation':{'search_method':'polygon-continuation-v1','continuation_scales':[.75,.85,.93,.98,1.]},
}

def stage_diagnostics(result):
    events=result.get('continuation_events',[]);pending=result.get('pending_continuation')
    stages=[s for e in events for s in e['stages']]+(pending.get('stages',[]) if pending else [])
    rigid=[e.get('rigid_diagnostics',{}) for e in events]+([pending['rigid_diagnostics']] if pending and 'rigid_diagnostics' in pending else [])
    return {'applicable':result.get('search_method')=='polygon-continuation-v1',
      'complete_cycle_records':len(events),'pending_cycle':bool(pending),
      'stage_calls':len(stages),'stage_optimizer_iterations':sum(s['iterations'] for s in stages),
      'stage_zero_iteration_count':sum(s['iterations']==0 for s in stages),
      'stage_deadline_count':sum(s['optimizer_status']=='deadline' for s in stages),
      'stages_with_energy_reduction':sum(s['final_energy'] is not None and s['initial_energy'] is not None and s['final_energy']<s['initial_energy'] for s in stages),
      'unit_scale_evaluated_stages':sum(s['scale']==1 and s['evaluations']>0 for s in stages),
      'rigid_polish_started':sum(bool(r.get('polish_started')) for r in rigid),
      'rigid_polish_completed_before_deadline':sum(bool(r.get('polish_completed_before_deadline')) for r in rigid),
      'rigid_final_repairs':sum(bool(r.get('repair_after')) for r in rigid),
      'rigid_statuses':[r.get('status','missing') for r in rigid],
      'rigid_methods':[r.get('polish_method') for r in rigid],
      'interpretation':'Visited scales and completed iterations are separate from optimizer convergence; partial stages are not claimed completed continuation.'}


def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def job_id(text):return hashlib.sha256(text.encode()).hexdigest()[:24]

def insert_job(db,key,instance_id,round_number,seed,allocation,pool,kind,payload):
    versioned='instance_payload' in {r[1] for r in db.execute('PRAGMA table_info(jobs)')}
    columns='id,instance_id,round,seed,allocation,pool,kind,created'+(',instance_payload' if versioned else '')
    values=[key,instance_id,round_number,seed,allocation,pool,kind,time.time()]+([payload] if versioned else [])
    db.execute('INSERT INTO jobs('+columns+') VALUES('+','.join('?' for v in values)+')',values)


def queue():
    started=time.process_time();db=budget.connect(DATABASE)
    if PLAN.exists():
        plan=json.loads(PLAN.read_text())
        found=db.execute('SELECT count(*) FROM jobs WHERE id IN ('+','.join('?' for _ in plan['jobs'])+')',[j['job_id'] for j in plan['jobs']]).fetchone()[0]
        if found==len(plan['jobs']):print(json.dumps({'status':'already queued','jobs':found}));return
        if found:raise RuntimeError('Partial pilot queue exists; refusing to overwrite its checkpoints')
    canonical={i['id']:i for i in map(json.loads,Path('catalog/instances.jsonl').read_text().splitlines())}
    ROOT.mkdir(parents=True,exist_ok=True);jobs=[];snapshots=[]
    for name in CASES:
        n=canonical[name]['n'];source=Path('results/checkpoints')/(name+'.json');snapshot=ROOT/(name+'-source-snapshot.json')
        raw=snapshot.read_bytes() if snapshot.exists() else source.read_bytes();state=json.loads(raw)
        if not snapshot.exists():snapshot.write_bytes(raw)
        instance=canonical[name];canonical_path=ROOT/(name+'-canonical-instance.json');atomic_json(canonical_path,instance)
        snapshots.append({'instance_id':name,'checkpoint_path':str(snapshot),'checkpoint_sha256':sha(snapshot),
                          'canonical_path':str(canonical_path),'canonical_sha256':sha(canonical_path),
                          'source_objective':state['objective'],'source_seed':state['seed'],'source_iteration':state['iteration']})
        for replica in (0,1):
            seed=int(hashlib.sha256(f'{PILOT}:{name}:paired-seed:{replica}'.encode()).hexdigest()[:8],16)
            for method,operators in METHODS.items():
                ident=f'{PILOT}-{name}-{method}-r{replica}';key=job_id(ident)
                payload=copy.deepcopy(instance);payload['id']=ident;payload.update(operators)
                payload['pilot_origin_instance']=name;payload['pilot_method']=method
                copied=copy.deepcopy(state);copied['instance_id']=ident;copied['seed']=-1;copied['iteration']=0
                copied['pilot_source_checkpoint_sha256']=sha(snapshot)
                checkpoint=Path('results/checkpoints')/(ident+'.json');atomic_json(checkpoint,copied)
                jobs.append({'job_id':key,'instance_id':ident,'original_instance_id':name,'n':n,'method':method,'replica':replica,'seed':seed,
                             'allocation':20,'pool':'search','kind':'pilot_search','round':-3,'checkpoint_path':str(checkpoint),
                             'checkpoint_initial_sha256':sha(checkpoint),'snapshot_path':str(snapshot),'snapshot_sha256':sha(snapshot),
                             'canonical_path':str(canonical_path),'initial_objective_exact':state['witness']['container'].get('radius',state['witness']['container'].get('side')),
                             'payload':payload})
    plan={'pilot':PILOT,'created_unix':time.time(),'design':'Three immutable polygon checkpoint starts, two paired seeds each, joint baseline vs unit-scale penalty control vs scale continuation; equal20CPU reservations; original iteration reset0 for all arms; RNG restarted from the shared paired seed.',
          'search_allocation_total':360,'certification_allocation_total':180,'methods':METHODS,'snapshots':snapshots,'jobs':jobs,
          'frozen_code_sha256':{str(p):sha(p) for p in [Path('packing_engine/search.py'),Path('packing_engine/geometry.py'),Path('packing_engine/nonlinear_polygons.py'),Path('packing_engine/polygon_continuation_v1.py'),Path('packing_engine/scheduler.py'),Path('tests/test_polygon_continuation.py')]}}
    atomic_json(PLAN,plan)
    with budget.transaction(db):
        for j in jobs:
            payload=json.dumps(j['payload']);db.execute('INSERT INTO instances(id,payload) VALUES (?,?)',(j['instance_id'],payload))
            insert_job(db,j['job_id'],j['instance_id'],-3,j['seed'],20,'search','pilot_search',payload)
        db.execute('INSERT INTO events VALUES (?,?,?)',(time.time(),'polygon_continuation_pilot_queued',json.dumps({'plan':str(PLAN),'jobs':18,'search_cpu_reserved_at_claim':360,'setup_process_cpu':time.process_time()-started})))
    print(json.dumps({'queued':len(jobs),'allocated_search_cpu':360,'plan':str(PLAN),'setup_cpu':time.process_time()-started}))
    db.close()


def status():
    db=budget.connect(DATABASE);plan=json.loads(PLAN.read_text());counts={};rows=[]
    for j in plan['jobs']:
        row=db.execute('SELECT status FROM jobs WHERE id=?',(j['job_id'],)).fetchone();state=row['status'] if row else 'missing';counts[state]=counts.get(state,0)+1
        rows.append({'instance':j['original_instance_id'],'method':j['method'],'replica':j['replica'],'status':state})
    certs=[]
    for j in plan['jobs']:
        row=db.execute('SELECT status FROM jobs WHERE id=?',(job_id(j['job_id']+':certify'),)).fetchone()
        if row:certs.append(row['status'])
    print(json.dumps({'search_counts':counts,'certification_counts':{v:certs.count(v) for v in set(certs)},'rows':rows},indent=2));db.close()


def queue_certificates():
    db=budget.connect(DATABASE);plan=json.loads(PLAN.read_text());new=[];pending=[]
    for j in plan['jobs']:
        certificate_id=job_id(j['job_id']+':certify')
        if db.execute('SELECT 1 FROM jobs WHERE id=?',(certificate_id,)).fetchone():continue
        a=db.execute("SELECT * FROM attempts WHERE job_id=? AND status='completed' AND result IS NOT NULL ORDER BY finished DESC LIMIT 1",(j['job_id'],)).fetchone()
        if a is None:pending.append(j['job_id']);continue
        result=json.loads(a['result']);folder=ROOT/j['instance_id'];folder.mkdir(parents=True,exist_ok=True)
        atomic_json(folder/'witness.json',result['witness']);atomic_json(folder/'search_result.json',result)
        canonical=json.loads(Path(j['canonical_path']).read_text())
        payload={'id':j['instance_id']+'-certificate','canonical_instance':canonical,'witness_path':str((folder/'witness.json').resolve())}
        allocation=10
        new.append((certificate_id,payload,allocation,j['seed']))
    with budget.transaction(db):
        for key,payload,allocation,seed in new:
            serialized=json.dumps(payload);db.execute('INSERT INTO instances(id,payload) VALUES (?,?)',(payload['id'],serialized))
            insert_job(db,key,payload['id'],-4,seed,allocation,'certification','certify',serialized)
        if new:db.execute('INSERT INTO events VALUES(?,?,?)',(time.time(),'polygon_continuation_pilot_certification_queued',json.dumps({'jobs':len(new),'allocated_cpu':sum(v[2] for v in new)})))
    print(json.dumps({'queued_certificates':len(new),'waiting_search_jobs':len(pending),'allocated_this_batch':sum(v[2] for v in new)}));db.close()


def analyze():
    started=time.process_time();plan=json.loads(PLAN.read_text());db=budget.connect(DATABASE);rows=[];incomplete=[]
    for j in plan['jobs']:
        a=db.execute("SELECT * FROM attempts WHERE job_id=? AND status='completed' AND result IS NOT NULL ORDER BY finished DESC LIMIT 1",(j['job_id'],)).fetchone()
        c=db.execute("SELECT * FROM attempts WHERE job_id=? AND status='completed' AND result IS NOT NULL ORDER BY finished DESC LIMIT 1",(job_id(j['job_id']+':certify'),)).fetchone()
        if not a or not c:incomplete.append(j['instance_id']);continue
        result=json.loads(a['result']);certificate=json.loads(c['result']);initial=Fraction(j['initial_objective_exact']);final=Fraction(certificate['objective'])
        all_attempts=db.execute('SELECT measured_cpu,charged_cpu,status FROM attempts WHERE job_id IN (?,?)',(j['job_id'],job_id(j['job_id']+':certify'))).fetchall()
        row={'instance_id':j['original_instance_id'],'method':j['method'],'replica':j['replica'],'seed':j['seed'],'job_id':j['job_id'],
             'initial_objective_exact':str(initial),'certified_objective_exact':str(final),'gain_exact':str(initial-final),'gain':float(initial-final),
             'relative_gain':float((initial-final)/initial),'search_process_cpu':a['measured_cpu'],'search_engine_cpu':result['cpu_seconds'],
             'search_charged_cpu':a['charged_cpu'],'certification_process_cpu':c['measured_cpu'],'certification_charged_cpu':c['charged_cpu'],
             'all_attempts_charged_cpu':sum(x['charged_cpu'] for x in all_attempts),'all_attempts_measured_cpu':sum(x['measured_cpu'] for x in all_attempts),
             'gain_per_search_process_cpu':float(initial-final)/max(a['measured_cpu'],1e-12),
             'valid':certificate['valid'],'canonical_binding_valid':certificate.get('canonical_binding_valid'),
             'iterations':result['iteration'],'operators':result['operators'],'stage_diagnostics':stage_diagnostics(result),'continuation_events':result.get('continuation_events',[]),'pending_continuation':result.get('pending_continuation'),'witness_path':str(ROOT/j['instance_id']/'witness.json')}
        rows.append(row)
    comparisons=[]
    for name in CASES:
        for replica in [0,1]:
            group=[r for r in rows if r['instance_id']==name and r['replica']==replica]
            if len(group)==3:
                best=min(Fraction(r['certified_objective_exact']) for r in group)
                comparisons.append({'instance_id':name,'replica':replica,'best_methods':[r['method'] for r in group if Fraction(r['certified_objective_exact'])==best],
                                    'gains':{r['method']:r['gain'] for r in group}})
    report={'pilot':PILOT,'plan_path':str(PLAN),'complete':not incomplete,'incomplete':incomplete,'runs':rows,'paired_comparisons':comparisons,
            'method_summary':{},'allocation_note':'Each search job reserves20CPU seconds; current scheduler gives the numerical engine approximately16CPU seconds after startup and safety margin. Actual process/search times are reported separately.',
            'novelty_assessment':'Not performed by this operator pilot. No method adoption or external submission.',
            'analysis_process_cpu_seconds':time.process_time()-started}
    for method in METHODS:
        rr=[r for r in rows if r['method']==method];report['method_summary'][method]={'runs':len(rr),'all_valid':all(r['valid'] and r['canonical_binding_valid'] for r in rr),
            'gain_sum':sum(r['gain'] for r in rr),'relative_gain_sum':sum(r['relative_gain'] for r in rr),
            'measured_search_process_cpu':sum(r['search_process_cpu'] for r in rr),
            'charged_search_cpu':sum(r['search_charged_cpu'] for r in rr),
            'paired_wins_including_ties':sum(method in r['best_methods'] for r in comparisons)}
    atomic_json('reports/polygon_continuation_pilot.json',report)
    print(json.dumps({'complete':report['complete'],'incomplete':incomplete,'methods':report['method_summary'],'pairs':comparisons},indent=2));db.close()

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('command',choices=['queue','status','certify','analyze']);args=p.parse_args()
    {'queue':queue,'status':status,'certify':queue_certificates,'analyze':analyze}[args.command]()
