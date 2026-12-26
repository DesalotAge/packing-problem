"""Bounded diagram-mask pilot; only the existing local queue executes work."""
from __future__ import annotations
import argparse,json,time,hashlib
from fractions import Fraction
from pathlib import Path
from .. import budget
from ..scheduler import atomic_json
from .lp_backtracking_pilot import insert_job

PREP=Path('reports/l_diagram_seed_v2_pilot_plan.json')
ROOT=Path('results/pilots/l_diagram_v2');PLAN=ROOT/'plan.json';DB=Path('results/queue.sqlite3')

def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def digest(value):return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':')).encode()).hexdigest()
def key(text):return hashlib.sha256(text.encode()).hexdigest()[:24]
def read(path):return json.loads(Path(path).read_text())
def require(test,message):
    if not test:raise ValueError(message)
def immutable(path,raw):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    try:
        with path.open('xb') as f:f.write(raw)
    except FileExistsError:require(path.read_bytes()==raw,'Immutable artifact differs: '+str(path))
def dump(path,value):immutable(path,(json.dumps(value,indent=2,sort_keys=True)+'\n').encode())


def check_preparation(prep):
    for frozen,expected in prep['frozen_code_sha256'].items():
        require(sha(frozen)==expected,'Prepared snapshot changed')
        source=Path('tests' if Path(frozen).name.startswith('test_') else 'packing_engine')/Path(frozen).name
        require(sha(source)==expected,'Prepared numerical implementation changed')
    require(sha(prep['diagnostic_path'])==prep['diagnostic_sha256'],'Diagnostic evidence changed')
    for case in prep['cases']:
        require(sha(case['canonical_path'])==case['canonical_sha256'],'Canonical input changed')
        require(sha(case['source_image']['path'])==case['source_image']['sha256'],'Source image changed')


def queue():
    started=time.process_time();db=budget.connect(DB)
    try:
        if PLAN.exists():
            plan=read(PLAN);existing=[db.execute('SELECT 1 FROM jobs WHERE id=?',(j['job_id'],)).fetchone() is not None for j in plan['jobs']]
            if all(existing):return {'status':'already_queued','jobs':len(existing),'process_cpu_seconds':time.process_time()-started}
            require(not any(existing),'Partial queued pilot requires inspection')
        else:
            prep=read(PREP);check_preparation(prep)
            fallback=read('results/l_container_validation/fallback_witnesses/manifest.json')['entries']
            cases={c['instance_id']:c for c in prep['cases']};jobs=[]
            for original in prep['jobs']:
                j=dict(original);case=cases[j['canonical_instance_id']];j['canonical_path']=case['canonical_path'];j['canonical_sha256']=case['canonical_sha256']
                j['checkpoint_path']=str(Path('results/checkpoints')/(j['instance_id']+'.json'))
                require(not Path(j['checkpoint_path']).exists(),'Pilot checkpoint already exists')
                witness=next(e for e in fallback if e['n']==j['payload']['n']);require(sha(witness['path'])==witness['sha256'],'Fallback witness changed')
                target=ROOT/'initial_witnesses'/(j['canonical_instance_id']+'.json');immutable(target,Path(witness['path']).read_bytes())
                j.update(initial_witness_path=str(target),initial_witness_sha256=sha(target),initial_objective_exact=read(target)['container']['side'])
                jobs.append(j)
            code=['__init__.py','scheduler.py','budget.py','search.py','geometry.py','diagram_batch.py','l_container_search_v1.py','l_diagram_seed_v1.py','l_diagram_seed_v2.py','l_diagram_variant_v1.py','verify_l_container_v1.py','l_diagram_pilot_v1.py']
            frozen={}
            for filename in code:
                path=ROOT/'frozen_code'/'packing_engine'/filename;immutable(path,(Path('packing_engine')/filename).read_bytes());frozen[str(path)]=sha(path)
            plan={**prep,'status':'authorized_queued_design','prepared_plan_path':str(PREP),'prepared_plan_sha256':sha(PREP),'jobs':jobs,'execution_frozen_code_sha256':frozen,
                  'created_unix':time.time(),'search_allocation_total':360,'certification_allocation_total':120}
            dump(PLAN,plan)
        check_preparation(plan)
        for frozen,expected in plan['execution_frozen_code_sha256'].items():
            require(sha(frozen)==expected and sha(Path('packing_engine')/Path(frozen).name)==expected,'Execution code changed before enqueue')
        with budget.transaction(db):
            for j in plan['jobs']:
                payload=json.dumps(j['payload']);db.execute('INSERT INTO instances VALUES (?,?)',(j['instance_id'],payload))
                insert_job(db,j['job_id'],j['instance_id'],-3,j['seed'],30,'search','pilot_search',payload)
            db.execute('INSERT INTO events VALUES (?,?,?)',(time.time(),'l_diagram_v2_paired_pilot_queued',json.dumps({'plan':str(PLAN),'jobs':12,'search_cpu':360,'certification_cpu':120})))
        return {'queued':len(plan['jobs']),'job_ids':[j['job_id'] for j in plan['jobs']],'search_cpu':360,'certification_cpu':120,'process_cpu_seconds':time.process_time()-started}
    finally:db.close()


def completed(db,job_id):
    return db.execute("SELECT * FROM attempts WHERE job_id=? AND status='completed' ORDER BY finished DESC LIMIT 1",(job_id,)).fetchone()


def collect():
    started=time.process_time();plan=read(PLAN);db=budget.connect(DB);new=[]
    try:
        for j in plan['jobs']:
            cert_id=key(j['job_id']+':certify');existing=db.execute('SELECT 1 FROM jobs WHERE id=?',(cert_id,)).fetchone()
            if existing:continue
            attempt=completed(db,j['job_id'])
            if attempt is None:continue
            result=json.loads(attempt['result']);folder=ROOT/j['instance_id'];canonical=read(j['canonical_path'])
            require(result['instance_id']==j['instance_id'] and result['diagram_extractor_arm']==j['arm'],'Search result identity mismatch')
            require(format(result['round_start_objective'],'.17g')==j['initial_objective_exact'],'Common deterministic fallback differs')
            dump(folder/'result.json',result);dump(folder/'witness.json',result['witness']);immutable(folder/'instance.json',Path(j['canonical_path']).read_bytes())
            payload={'id':j['instance_id']+'-certificate','canonical_instance':canonical,'witness_path':str(folder/'witness.json')}
            new.append((cert_id,payload,j['seed']))
        with budget.transaction(db):
            for cert_id,payload,seed in new:
                raw=json.dumps(payload);db.execute('INSERT INTO instances VALUES (?,?)',(payload['id'],raw));insert_job(db,cert_id,payload['id'],-4,seed,10,'certification','certify_l_container',raw)
        return {'queued_certificates':len(new),'job_ids':[x[0] for x in new],'process_cpu_seconds':time.process_time()-started}
    finally:db.close()


def bound_certificate(certificate,witness,canonical,*,circle=False):
    require(certificate.get('valid') is True and certificate.get('canonical_binding_valid') is True,'Independent certificate is invalid')
    require(certificate['witness_sha256']==digest(witness),'Certificate witness identity mismatch')
    field='instance_sha256' if circle else 'canonical_instance_sha256'
    require(certificate[field]==digest(canonical),'Certificate canonical identity mismatch')
    objective=witness['container']['radius' if circle else 'side']
    require(Fraction(certificate['objective'])==Fraction(objective),'Certificate objective mismatch')
    return Fraction(objective)


def analyze():
    started=time.process_time();plan=read(PLAN);db=budget.connect(DB);rows=[];pending=[]
    try:
        for j in plan['jobs']:
            a=completed(db,j['job_id']);c=completed(db,key(j['job_id']+':certify'))
            if a is None or c is None:pending.append(j['instance_id']);continue
            result=json.loads(a['result']);certificate=json.loads(c['result']);canonical=read(j['canonical_path']);folder=ROOT/j['instance_id']
            value=bound_certificate(certificate,result['witness'],canonical);dump(folder/'certificate.json',certificate)
            source=result.get('source_provenance') or {};hist=result.get('history',[])
            rows.append({'instance_id':j['canonical_instance_id'],'replica':j['replica'],'arm':j['arm'],'valid':True,'objective_exact':str(value),
              'gain_over_common_start_exact':str(Fraction(j['initial_objective_exact'])-value),'source_status':source.get('status','accepted' if source.get('fit_diagnostics') else 'missing'),
              'source_repaired_objective':source.get('repaired_objective'),'source_adopted':source.get('adopted_as_numerical_start',False),
              'source_rejection_reason':source.get('reason'),'source_max_relative_rms':max([f['relative_vertex_rms'] for f in source.get('fit_diagnostics',[])] or [0]),
              'integer_initializer_improvements':result.get('operators',{}).get('integer_cell_initializer',{}).get('improvements',0),
              'operators':result['operators'],'history':hist,'search_measured_cpu':a['measured_cpu'],'search_charged_cpu':a['charged_cpu'],
              'certification_measured_cpu':c['measured_cpu'],'certification_charged_cpu':c['charged_cpu']})
        pairs=[]
        for name in ('L-in-L-6','L-in-L-19','L-in-L-20'):
            for replica in (0,1):
                group={r['arm']:r for r in rows if r['instance_id']==name and r['replica']==replica}
                if set(group)=={'v1','v2'}:
                    gain=Fraction(group['v1']['objective_exact'])-Fraction(group['v2']['objective_exact'])
                    pairs.append({'instance_id':name,'replica':replica,'v2_advantage_exact':str(gain),'v2_advantage':float(gain)})
        report={'rows':rows,'pairs':pairs,'pending':pending,'complete':not pending,'all_completed_valid':all(r['valid'] for r in rows),
                'adopted':False,'decision':'Await all exact certificates and lead review; no automatic adoption',
                'search_measured_cpu_total':sum(r['search_measured_cpu'] for r in rows),'certification_measured_cpu_total':sum(r['certification_measured_cpu'] for r in rows),
                'process_cpu_seconds':time.process_time()-started}
        atomic_json('reports/l_diagram_seed_v2_pilot_results.json',report);return report
    finally:db.close()


def collect_seed_certificates():
    started=time.process_time();receipt=read('reports/certified_seed_refresh_v2_queue_receipt.json');db=budget.connect(DB);rows=[];pending=[]
    try:
        for j in receipt['jobs']:
            a=completed(db,j['job_id'])
            if a is None:pending.append(j['canonical_instance_id']);continue
            folder=Path(j['folder']);certificate=json.loads(a['result']);value=bound_certificate(certificate,read(folder/'witness.json'),read(folder/'instance.json'),circle=True)
            require(certificate['instance_id']==j['canonical_instance_id'],'Seed certificate instance mismatch')
            dump(folder/'certificate.json',certificate)
            rows.append({'instance_id':j['canonical_instance_id'],'job_id':j['job_id'],'certificate_path':str(folder/'certificate.json'),'certificate_file_sha256':sha(folder/'certificate.json'),
                         'valid':True,'objective_exact':str(value),'measured_cpu':a['measured_cpu'],'charged_cpu':a['charged_cpu']})
        result={'rows':rows,'pending':pending,'complete':not pending,'all_completed_valid':all(r['valid'] for r in rows),
                'total_measured_certification_cpu':sum(r['measured_cpu'] for r in rows),'total_charged_certification_cpu':sum(r['charged_cpu'] for r in rows),
                'process_cpu_seconds':time.process_time()-started,'scope':'Feasibility of numerical conversions only; no newly attributed search or record gain'}
        atomic_json('reports/certified_seed_refresh_v2_validity.json',result);return result
    finally:db.close()


def status():
    plan=read(PLAN);db=budget.connect(DB);counts={'search':{},'certification':{}}
    try:
        for j in plan['jobs']:
            for group,jid in [('search',j['job_id']),('certification',key(j['job_id']+':certify'))]:
                row=db.execute('SELECT status FROM jobs WHERE id=?',(jid,)).fetchone();state=row['status'] if row else 'not_queued';counts[group][state]=counts[group].get(state,0)+1
        return counts
    finally:db.close()

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('command',choices=['queue','collect','analyze','seed-certificates','status']);command=parser.parse_args().command
    result={'queue':queue,'collect':collect,'analyze':analyze,'seed-certificates':collect_seed_certificates,'status':status}[command]()
    print(json.dumps(result))
