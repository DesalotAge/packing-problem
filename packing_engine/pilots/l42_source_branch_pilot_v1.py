"""Accounted42-L branch pilot gated on the supplementary exact certificate."""
import json,time
from fractions import Fraction
from pathlib import Path
from .. import budget
from ..scheduler import atomic_json
from .lp_backtracking_pilot import insert_job
from .l_diagram_pilot_v1 import sha,key,read,require,immutable,dump,completed,bound_certificate

ROOT=Path('results/pilots/l42_source_branch_v1');PLAN=ROOT/'plan.json';DB=Path('results/queue.sqlite3')
PROPOSAL=Path('reports/l42_source_branch_pilot_proposal.json')
ARMS=('existing_incumbent_control','source_branch_fixed_angles','source_branch_octant_snap_then_fixed_angle')

def queue():
    started=time.process_time();db=budget.connect(DB)
    try:
        if PLAN.exists():
            plan=read(PLAN);exists=[db.execute('SELECT 1 FROM jobs WHERE id=?',(j['job_id'],)).fetchone() is not None for j in plan['jobs']]
            if all(exists):return {'status':'already_queued','jobs':len(exists)}
            require(not any(exists),'Partial branch pilot requires inspection')
        else:
            sourcejob=db.execute("SELECT * FROM jobs WHERE instance_id='L-in-L-42-l-container-cert' AND kind='certify_l_container'").fetchone()
            a=completed(db,sourcejob['id']) if sourcejob else None
            if a is None:return {'status':'waiting_for_42_supplementary_exact_certificate','queued':0}
            source_payload=json.loads(sourcejob['instance_payload']);canonical=source_payload['canonical_instance'];witness_path=Path(source_payload['witness_path']);witness=read(witness_path);certificate=json.loads(a['result'])
            objective=bound_certificate(certificate,witness,canonical);require(canonical['id']=='L-in-L-42' and canonical['n']==42,'Wrong source canonical case')
            proposal=read(PROPOSAL);diagnostic=Path(proposal['diagnostic_path']);require(sha(diagnostic)==proposal['diagnostic_sha256'],'Diagnostic source changed')
            fallback=ROOT/'sources'/'fallback_witness.json';cp=ROOT/'sources'/'canonical_instance.json';proof=ROOT/'sources'/'fallback_certificate.json';dp=ROOT/'sources'/'offset_diagnostic.json'
            immutable(fallback,witness_path.read_bytes());dump(cp,canonical);dump(proof,certificate);immutable(dp,diagnostic.read_bytes())
            jobs=[]
            for replica,seed in enumerate(proposal['paired_seeds']):
                for arm in ARMS:
                    ident=f'l42-source-branch-v1-{arm}-r{replica}';jid=key(ident);checkpoint=Path('results/checkpoints')/(ident+'.json');require(not checkpoint.exists(),'Pilot checkpoint exists')
                    payload={**canonical,'id':ident,'search_method':'l42-source-branch-v1','l42_branch_arm':arm,
                             'l42_fallback_witness':{'path':str(fallback),'sha256':sha(fallback)},'l42_source_diagnostic':{'path':str(dp),'sha256':sha(dp)},'pilot_origin_instance':'L-in-L-42'}
                    jobs.append({'job_id':jid,'instance_id':ident,'replica':replica,'seed':seed,'arm':arm,'payload':payload,'allocation_cpu_seconds':30,
                                 'canonical_path':str(cp),'canonical_sha256':sha(cp),'source_exact_objective':str(objective),'checkpoint_path':str(checkpoint)})
            paths=['__init__.py','budget.py','scheduler.py','search.py','geometry.py','l_container_search_v1.py','l42_source_branch_v1.py','l42_source_branch_pilot_v1.py','verify_l_container_v1.py']
            frozen={}
            for name in paths:
                target=ROOT/'frozen_code'/'packing_engine'/name;immutable(target,(Path('packing_engine')/name).read_bytes());frozen[str(target)]=sha(target)
            plan={'status':'authorized_design','jobs':jobs,'search_allocation_total':180,'certification_allocation_total':60,'source_proof_job_id':sourcejob['id'],
                  'source_proof_attempt_id':a['id'],'source_witness_path':str(fallback),'source_witness_sha256':sha(fallback),'source_certificate_path':str(proof),'source_certificate_sha256':sha(proof),
                  'diagnostic_path':str(dp),'diagnostic_sha256':sha(dp),'proposal_path':str(PROPOSAL),'proposal_sha256':sha(PROPOSAL),'frozen_code_sha256':frozen,
                  'operational_goal':'Exact S<7, not a record or a completed infinite-family construction','source_claim':'Inset-model image estimates, not published original coordinates',
                  'algorithm':'Own branch is repaired and retained even when worse than fallback; fixed-angle LP with trust .05,.15,.4 and everyfourth step translation jitter sigma.003; snapped arm starts at nearestpi/4. Unit shapes remain fixed. All numerical work charged inside jobs.'}
            dump(PLAN,plan)
        for frozen,expected in plan['frozen_code_sha256'].items():require(sha(frozen)==expected and sha(Path('packing_engine')/Path(frozen).name)==expected,'Code changed before queue')
        with budget.transaction(db):
            for j in plan['jobs']:
                payload=json.dumps(j['payload']);db.execute('INSERT INTO instances VALUES (?,?)',(j['instance_id'],payload));insert_job(db,j['job_id'],j['instance_id'],-3,j['seed'],30,'search','pilot_search',payload)
            db.execute('INSERT INTO events VALUES (?,?,?)',(time.time(),'l42_source_branch_pilot_queued',json.dumps({'plan':str(PLAN),'jobs':6,'search_cpu':180,'certification_cpu':60})))
        return {'queued':6,'job_ids':[j['job_id'] for j in plan['jobs']],'process_cpu_seconds':time.process_time()-started}
    finally:db.close()


def collect():
    if not PLAN.exists():return {'status':'not_queued'}
    plan=read(PLAN);db=budget.connect(DB);new=[]
    try:
        for j in plan['jobs']:
            certid=key(j['job_id']+':certify')
            if db.execute('SELECT 1 FROM jobs WHERE id=?',(certid,)).fetchone():continue
            a=completed(db,j['job_id'])
            if a is None:continue
            result=json.loads(a['result']);require(result['arm']==j['arm'] and result['instance_id']==j['instance_id'],'Search identity mismatch')
            require(Fraction(result['round_start_objective_exact'])==Fraction(j['source_exact_objective']),'Initial bound mismatch')
            folder=ROOT/j['instance_id'];dump(folder/'result.json',result);dump(folder/'witness.json',result['witness']);immutable(folder/'instance.json',Path(j['canonical_path']).read_bytes())
            payload={'id':j['instance_id']+'-certificate','canonical_instance':read(j['canonical_path']),'witness_path':str(folder/'witness.json')};new.append((certid,payload,j['seed']))
        with budget.transaction(db):
            for certid,payload,seed in new:
                raw=json.dumps(payload);db.execute('INSERT INTO instances VALUES (?,?)',(payload['id'],raw));insert_job(db,certid,payload['id'],-4,seed,10,'certification','certify_l_container',raw)
        return {'queued_certificates':len(new),'job_ids':[x[0] for x in new]}
    finally:db.close()


def analyze():
    if not PLAN.exists():return {'status':'not_queued'}
    plan=read(PLAN);db=budget.connect(DB);rows=[];pending=[]
    try:
        for j in plan['jobs']:
            a=completed(db,j['job_id']);c=completed(db,key(j['job_id']+':certify'))
            if a is None or c is None:pending.append(j['instance_id']);continue
            result=json.loads(a['result']);certificate=json.loads(c['result']);canonical=read(j['canonical_path']);value=bound_certificate(certificate,result['witness'],canonical)
            dump(ROOT/j['instance_id']/'certificate.json',certificate)
            rows.append({'replica':j['replica'],'arm':j['arm'],'valid':True,'objective_exact':str(value),'gain_over_prior_exact':str(Fraction(j['source_exact_objective'])-value),
              'below_seven':value<7,'delta_exact':str(7-value),'initial_branch_size':result['initial_branch_size'],'final_branch_size':result['branch_best_size'],
              'operators':result['operators'],'history':result['history'],'events':result['events'],'search_measured_cpu':a['measured_cpu'],'search_charged_cpu':a['charged_cpu'],
              'certification_measured_cpu':c['measured_cpu'],'certification_charged_cpu':c['charged_cpu']})
        report={'rows':rows,'pending':pending,'complete':not pending,'adopted':False,'operational_base_found':any(r['below_seven'] for r in rows),'record_novelty_claimed':False,
                'search_measured_cpu_total':sum(r['search_measured_cpu'] for r in rows),'certification_measured_cpu_total':sum(r['certification_measured_cpu'] for r in rows),
                'decision':'Await complete matched exact-certified results; no automatic adoption'}
        atomic_json('reports/l42_source_branch_v1_results.json',report);return report
    finally:db.close()

if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser();parser.add_argument('command',choices=['queue','collect','analyze']);command=parser.parse_args().command
    print(json.dumps({'queue':queue,'collect':collect,'analyze':analyze}[command]()))
