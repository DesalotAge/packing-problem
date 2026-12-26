"""Accounted paired structural pilots on the existing local worker queue."""
from __future__ import annotations
import copy,hashlib,json,time
from fractions import Fraction
from pathlib import Path
from .. import budget
from ..scheduler import atomic_json
from .lp_backtracking_pilot import insert_job,sha,job_id

DB=Path('results/queue.sqlite3')
ROOT=Path('results/pilots/square_structures_v1')
PLAN=ROOT/'plan.json'


def queue():
    db=budget.connect(DB)
    if PLAN.exists():raise RuntimeError('Pilot plan already exists; inspect status instead of replacing')
    canonical={x['id']:x for x in map(json.loads,Path('catalog/instances.jsonl').read_text().splitlines())}
    neighbors=json.loads(Path('catalog/extra_seeds/square_neighbors/manifest.json').read_text())
    entries={int(e['n']):e for e in neighbors['entries']}
    ROOT.mkdir(parents=True,exist_ok=True);jobs=[]
    for n in (101,104,107):
        name=f'squares-{n}';instance=canonical[name]
        source=Path('results/checkpoints')/(name+'.json');state=json.loads(source.read_text())
        snapshot=ROOT/(name+'-snapshot.json');atomic_json(snapshot,state)
        cp=ROOT/(name+'-canonical.json');atomic_json(cp,instance)
        neighbor=entries[n+1];np=Path(neighbor['state_path']);assert sha(np)==neighbor['state_sha256']
        neighbor_state=json.loads(np.read_text())
        for replica in (0,1):
            seed=int(hashlib.sha256(f'square-structures-v1:{name}:{replica}'.encode()).hexdigest()[:8],16)
            for method in ('baseline','structural'):
                ident=f'square-structures-v1-{name}-{method}-r{replica}';key=job_id(ident)
                payload=copy.deepcopy(instance);payload['id']=ident
                payload['search_method']='square-structures-v1' if method=='structural' else 'frozen-square-baseline'
                payload['square_neighbor_states']=[neighbor_state];payload['pilot_origin_instance']=name
                # Start with adjacent transfer so even bounded runs exercise its actual membership change.
                payload['square_structural_operators']=['adjacent_transfer','coherent_band','corner_partition','cluster_reinsert','fixed_angle_lp']
                copied=copy.deepcopy(state);copied.update(instance_id=ident,seed=-1,iteration=0)
                checkpoint=Path('results/checkpoints')/(ident+'.json');atomic_json(checkpoint,copied)
                jobs.append({'job_id':key,'instance_id':ident,'original_instance_id':name,'replica':replica,'seed':seed,'method':method,
                    'allocation':30,'canonical_path':str(cp),'snapshot_path':str(snapshot),'snapshot_sha256':sha(snapshot),
                    'checkpoint_path':str(checkpoint),'checkpoint_initial_sha256':sha(checkpoint),
                    'initial_objective_exact':state['witness']['container']['side'],'payload':payload})
    plan={'pilot':'square-structures-v1','design':'Three published-source square checkpoints, two paired seeds, two methods;30CPU seconds per run. Neighboring public102/105/108 configurations are deletion-transfer inputs. No benchmark or source feasibility inferred from numerical coordinates.',
          'created_unix':time.time(),'jobs':jobs,'search_allocation_total':360,'certification_allocation_total':360,
          'code_sha256':{p:sha(p) for p in ['packing_engine/search.py','packing_engine/geometry.py','packing_engine/square_structures_v1.py','packing_engine/structural_pilots.py','packing_engine/scheduler.py']}}
    atomic_json(PLAN,plan)
    with budget.transaction(db):
        for j in jobs:
            payload=json.dumps(j['payload']);db.execute('INSERT INTO instances VALUES (?,?)',(j['instance_id'],payload))
            insert_job(db,j['job_id'],j['instance_id'],-3,j['seed'],j['allocation'],'search','pilot_search',payload)
        db.execute('INSERT INTO events VALUES(?,?,?)',(time.time(),'square_structural_pilot_queued',json.dumps({'plan':str(PLAN),'jobs':len(jobs)})))
    print(json.dumps({'queued':len(jobs),'plan':str(PLAN)}))


def certificates():
    plan=json.loads(PLAN.read_text());db=budget.connect(DB);new=[]
    for j in plan['jobs']:
        key=job_id(j['job_id']+':certify')
        if db.execute('SELECT 1 FROM jobs WHERE id=?',(key,)).fetchone():continue
        a=db.execute("SELECT result FROM attempts WHERE job_id=? AND status='completed' ORDER BY finished DESC LIMIT 1",(j['job_id'],)).fetchone()
        if not a:continue
        result=json.loads(a['result']);folder=ROOT/j['instance_id'];folder.mkdir(parents=True,exist_ok=True)
        atomic_json(folder/'witness.json',result['witness']);atomic_json(folder/'search_result.json',result)
        payload={'id':j['instance_id']+'-certificate','canonical_instance':json.loads(Path(j['canonical_path']).read_text()),'witness_path':str((folder/'witness.json').resolve())}
        new.append((key,payload,j['seed']))
    with budget.transaction(db):
        for key,payload,seed in new:
            text=json.dumps(payload);db.execute('INSERT INTO instances VALUES (?,?)',(payload['id'],text))
            insert_job(db,key,payload['id'],-4,seed,30,'certification','certify',text)
    print(json.dumps({'queued_certificates':len(new)}))


def analyze():
    plan=json.loads(PLAN.read_text());db=budget.connect(DB);rows=[];pending=[]
    for j in plan['jobs']:
        a=db.execute("SELECT * FROM attempts WHERE job_id=? AND status='completed' ORDER BY finished DESC LIMIT 1",(j['job_id'],)).fetchone()
        c=db.execute("SELECT * FROM attempts WHERE job_id=? AND status='completed' ORDER BY finished DESC LIMIT 1",(job_id(j['job_id']+':certify'),)).fetchone()
        if not a or not c:pending.append(j['instance_id']);continue
        result=json.loads(a['result']);certificate=json.loads(c['result']);valid=certificate.get('valid') and certificate.get('canonical_binding_valid')
        gain=Fraction(j['initial_objective_exact'])-Fraction(certificate['objective']) if valid else None
        rows.append({'instance_id':j['original_instance_id'],'replica':j['replica'],'method':j['method'],'valid':bool(valid),
          'certified_objective':certificate.get('objective'),'gain_exact':str(gain) if gain is not None else None,'gain':float(gain) if gain is not None else None,
          'operators':result['operators'],'events':result.get('structural_events',[]),'process_cpu':a['measured_cpu'],'charged_search_cpu':a['charged_cpu'],'charged_certification_cpu':c['charged_cpu']})
    pairs=[]
    for name in ('squares-101','squares-104','squares-107'):
        for replica in (0,1):
            group=[r for r in rows if r['instance_id']==name and r['replica']==replica]
            if len(group)==2 and all(r['valid'] for r in group):
                best=min(Fraction(r['certified_objective']) for r in group)
                pairs.append({'instance_id':name,'replica':replica,'best_methods':[r['method'] for r in group if Fraction(r['certified_objective'])==best]})
    report={'complete':not pending,'pending':pending,'runs':rows,'paired_comparisons':pairs,'novelty':'Not assessed here; admissibility and paired gains only.'}
    atomic_json('reports/square_structural_pilot.json',report);print(json.dumps({'complete':not pending,'pairs':pairs,'pending_count':len(pending)}))

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('command',choices=['queue','certify','analyze']);args=p.parse_args()
    {'queue':queue,'certify':certificates,'analyze':analyze}[args.command]()
