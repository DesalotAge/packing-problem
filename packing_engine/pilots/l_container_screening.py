"""Supplementary screening of the nine originally unsupported L containers.

Uses the existing queue only. Historical 589-instance screening stays intact;
this separately dated batch closes catalogue coverage rather than rewriting it.
"""
from __future__ import annotations
import csv,hashlib,json,time,shutil
from fractions import Fraction as F
from pathlib import Path
from .. import budget
from ..scheduler import atomic_json

ROOT=Path('results/supplementary/l_containers_v1');PLAN=ROOT/'plan.json';DB=Path('results/queue.sqlite3')


def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def queue():
    if PLAN.exists():
        plan=json.loads(PLAN.read_text());db=budget.connect(DB)
        found=[bool(db.execute('SELECT 1 FROM jobs WHERE id=?',(j['job_id'],)).fetchone()) for j in plan['jobs']]
        if all(found):
            print(json.dumps({'already_queued':len(found),'plan':str(PLAN)}));return
        if any(found):raise RuntimeError('Partial supplementary commit; inspect rather than silently replacing')
        # Recover a stop after durable plan write but before atomic enqueue.
        for frozen,digest in plan['frozen_code_sha256'].items():
            if sha(frozen)!=digest or sha(Path('packing_engine')/Path(frozen).name)!=digest:raise RuntimeError('Code changed since uncommitted plan; review before recovery')
        if sha(plan['verifier_audit_path'])!=plan['verifier_audit_sha256']:raise RuntimeError('Independent review changed before queue recovery')
        specs=[{'instance':j['payload'],'round_number':1,'allocation':90,'kind':'supplementary_search','pool':'search'} for j in plan['jobs']]
        budget.enqueue_many(db,specs);print(json.dumps({'recovered_enqueue':len(specs)}));return
    review=Path('reports/l_container_verifier_audit.json')
    if not review.exists():raise RuntimeError('Independent verifier audit must precede supplementary screening')
    audit=json.loads(review.read_text())
    if not audit.get('approved_for_screening'):raise RuntimeError('Independent L-container verifier gate has not passed')
    if audit.get('checker_sha256')!=sha('packing_engine/verify_l_container_v1.py'):raise RuntimeError('Checker changed since independent review')
    catalogue={x['id']:x for x in map(json.loads,Path('catalog/instances.jsonl').read_text().splitlines())}
    sources=json.loads(Path('catalog/extra_seeds/l_in_l/manifest.json').read_text());specs=[];jobs=[];ROOT.mkdir(parents=True,exist_ok=True)
    for e in sources['entries']:
        canonical={**catalogue[e['instance_id']],**e['proposed_override']}
        canonical['source_normalization_audit']='reports/l_in_l_source_normalization_audit.md'
        path=ROOT/(e['instance_id']+'-canonical.json');atomic_json(path,canonical)
        source=e['source_image'];assert sha(source['path'])==source['sha256']
        payload={**canonical,'search_method':'l-container-search-v1','l_diagram_target':{'path':source['path'],'sha256':source['sha256'],'url':source['url']}}
        specs.append({'instance':payload,'round_number':1,'allocation':90,'kind':'supplementary_search','pool':'search'})
        jobs.append({'instance_id':canonical['id'],'canonical_path':str(path),'canonical_sha256':sha(path),'payload':payload,'allocation':90,
                     'source_image_sha256':source['sha256'],'checkpoint_path':str(Path('results/checkpoints')/(canonical['id']+'.json'))})
    assert len(jobs)==9
    code=['__init__.py','scheduler.py','budget.py','search.py','geometry.py','l_container_search_v1.py','l_diagram_seed_v1.py','diagram_batch.py','verify_l_container_v1.py','l_container_screening.py']
    frozen=ROOT/'frozen_code'/'packing_engine';frozen.mkdir(parents=True,exist_ok=True)
    for name in code:shutil.copyfile(Path('packing_engine')/name,frozen/name)
    plan={'created_unix':time.time(),'purpose':'Nine supplementary 90CPU-second screenings; initial historical screening remains589. All598 catalogue cases will have a search attempt if this batch completes.',
          'search_allocation_total':810,'certification_allocation_total':270,'jobs':jobs,'verifier_audit_path':str(review),'verifier_audit_sha256':sha(review),
          'normalization_manifest_sha256':sha('catalog/extra_seeds/l_in_l/manifest.json'),'frozen_code_sha256':{str(frozen/name):sha(frozen/name) for name in code},
          'benchmark_scope':'Same canonical public instances, source short-side normalization corrected only in these immutable inputs. Raster estimates are not source coordinates.'}
    # Predict deterministic IDs to persist the complete reviewable plan before commit.
    for j in jobs:j['job_id']=hashlib.sha256(f"{j['instance_id']}:1:0:supplementary_search".encode()).hexdigest()[:24]
    atomic_json(PLAN,plan);db=budget.connect(DB);ids=budget.enqueue_many(db,specs)
    assert ids==[j['job_id'] for j in jobs]
    db.execute('INSERT INTO events VALUES(?,?,?)',(time.time(),'l_container_supplementary_screening_queued',json.dumps({'plan':str(PLAN),'jobs':9,'search_allocation':810,'certification_allocation':270})))
    print(json.dumps({'queued':len(ids),'plan':str(PLAN)}))


def certificates():
    plan=json.loads(PLAN.read_text());db=budget.connect(DB);specs=[]
    for j in plan['jobs']:
        cert_id=j['instance_id']+'-l-container-cert'
        if db.execute("SELECT 1 FROM jobs WHERE instance_id=? AND kind='certify_l_container'",(cert_id,)).fetchone():continue
        a=db.execute("SELECT * FROM attempts WHERE job_id=? AND status='completed' ORDER BY finished DESC LIMIT 1",(j['job_id'],)).fetchone()
        if not a:continue
        result=json.loads(a['result']);folder=Path('results/certified')/(j['instance_id']+'-supplementary-v1');folder.mkdir(parents=True,exist_ok=True)
        atomic_json(folder/'witness.json',result['witness']);atomic_json(folder/'experiment.json',{'job':j,'attempt_id':a['id'],'result':result})
        canonical=json.loads(Path(j['canonical_path']).read_text());atomic_json(folder/'instance.json',canonical)
        shutil.copyfile('packing_engine/verify_l_container_v1.py',folder/'check_certificate.py')
        payload={'id':cert_id,'canonical_instance':canonical,'witness_path':str((folder/'witness.json').resolve())}
        specs.append({'instance':payload,'round_number':-4,'allocation':30,'kind':'certify_l_container','pool':'certification'})
    ids=budget.enqueue_many(db,specs) if specs else []
    print(json.dumps({'queued_certificates':len(ids)}))


def analyze():
    from ..verify import compare_bound
    from ..verify_l_container_v1 import render_svg
    plan=json.loads(PLAN.read_text());db=budget.connect(DB);rows=[];pending=[]
    for j in plan['jobs']:
        a=db.execute("SELECT * FROM attempts WHERE job_id=? AND status='completed' ORDER BY finished DESC LIMIT 1",(j['job_id'],)).fetchone()
        c=db.execute("SELECT a.* FROM attempts a JOIN jobs j ON j.id=a.job_id WHERE j.instance_id=? AND j.kind='certify_l_container' AND a.status='completed' ORDER BY a.finished DESC LIMIT 1",(j['instance_id']+'-l-container-cert',)).fetchone()
        if not a or not c:pending.append(j['instance_id']);continue
        result=json.loads(a['result']);certificate=json.loads(c['result']);canonical=json.loads(Path(j['canonical_path']).read_text())
        folder=Path('results/certified')/(j['instance_id']+'-supplementary-v1');atomic_json(folder/'certificate.json',certificate)
        valid=certificate.get('valid',False) and certificate.get('canonical_binding_valid',False)
        comparison=compare_bound(certificate['objective'],canonical['benchmark']['interval'],'minimize') if valid else {}
        category='B' if comparison.get('strictly_better_than_entire_interval') else 'D'
        assessment={'instance_id':j['instance_id'],'valid':valid,'category':category,'witness_sha256':certificate['witness_sha256'],
                    'certified_objective':certificate.get('objective'),'comparison':comparison,'novelty_verified':False,
                    'reason':'Exact supplementary admissibility only; fresh independent record comparison not assigned by this helper.','benchmark':canonical['benchmark']}
        atomic_json(folder/'assessment.json',assessment)
        if valid:render_svg(result['witness'],folder/'configuration.svg')
        row={'instance_id':j['instance_id'],'family':canonical['family'],'n':canonical['n'],'objective':result['objective'],
             'objective_exact':certificate.get('objective'),'benchmark':canonical['benchmark']['value'],'category':category,'certified':bool(valid),
             'relative_gap':float((F(certificate['objective'])-F(canonical['benchmark']['interval']['lower']))/F(canonical['benchmark']['interval']['lower'])) if valid else None,
             'gain_per_cpu':result['objective_gain']/max(a['measured_cpu'],1e-30),'search_measured_cpu':a['measured_cpu'],'certification_measured_cpu':c['measured_cpu'],
             'charged_cpu':a['charged_cpu']+c['charged_cpu'],'operators':result['operators'],'source_provenance':result.get('source_provenance'),'folder':str(folder)}
        rows.append(row)
    report={'complete':not pending,'pending':pending,'runs':rows,'original_screened_instances':589,'supplementary_completed_certificates':len(rows),
            'combined_screened_instances':589+len(rows),'no_automatic_novelty_claim':True,'plan':str(PLAN)}
    atomic_json('reports/l_container_supplementary_screening.json',report)
    fields=['instance_id','family','n','objective','objective_exact','benchmark','relative_gap','gain_per_cpu','category','certified']
    with Path('results/supplementary_l_leaderboard.csv').open('w',newline='') as f:
        writer=csv.DictWriter(f,fields,extrasaction='ignore');writer.writeheader();writer.writerows(rows)
    print(json.dumps({'complete':not pending,'pending':pending,'valid':sum(r['certified'] for r in rows),'rows':len(rows)}))


if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('command',choices=['queue','certify','analyze']);args=p.parse_args()
    {'queue':queue,'certify':certificates,'analyze':analyze}[args.command]()
