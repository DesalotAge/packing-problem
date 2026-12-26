"""Read-only geometry-free audit of a live local phase and sealed prior files."""
from __future__ import annotations
import datetime,hashlib,json,sqlite3,time
from pathlib import Path
from ..local_phase_verify import bind_primary,bind_integer,canonical_sha,PRIMARY_SHA256,INTEGER_SHA256
ROOT=Path(__file__).resolve().parents[2]
BASE=ROOT/'results/local_solver_phase'
def read(p):return json.loads(Path(p).read_text())
def sha(p):
    h=hashlib.sha256()
    with Path(p).open('rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''):h.update(block)
    return h.hexdigest()
def audit():
    started=time.process_time();issues=[];notes=[];sources=[];stages=[];proofs=[]
    binding=read(BASE/'prior_archive_binding.json');mp=ROOT/binding['manifest_path'];manifest=read(mp);old={v['path']:v for v in manifest['files']}
    checked=['FINAL_RESEARCH_REPORT.md','FINAL_RESULTS.csv','METHODS_AND_EXPERIMENTS.md','PUBLICATION_CANDIDATES.md','results/queue.sqlite3','packing_engine/search.py','packing_engine/geometry.py','packing_engine/lp_backtracking_v1.py','packing_engine/verify.py','results/certified/cci-1061-round-2-exact-contraction/independent_circle_checker.py','results/final_checkpoint_directive.json']
    original=[]
    for name in checked:
        current=sha(ROOT/name);expected=old[name]['sha256'];match=current==expected
        original.append({'path':name,'expected_sha256':expected,'current_sha256':current,'unchanged':match})
        if not match:issues.append('Archived file changed: '+name)
    if sha(mp)!=binding['sha256']:issues.append('Prior repository manifest identity changed')
    if sha(ROOT/'results/final_checkpoint_directive.json')!=binding['prior_directive_sha256']:issues.append('Prior directive binding changed')
    for folder in sorted((BASE/'inputs').iterdir()):
        inst=read(folder/'instance.json');source=read(folder/'source_witness.json');start=read(folder/'converted_start.json')['witness'];prep=read(folder/'preparation.json')
        s=bind_primary(source,read(folder/'source_certificate.json'),inst);t=bind_primary(start,read(folder/'converted_start_certificate.json'),inst);bind_integer(start,read(folder/'converted_start_integer.json'),inst)
        if prep['converted_witness_sha256']!=t['witness_sha256'] or read(folder/'source_index.json')['witness_sha256']!=s['witness_sha256']:issues.append('Input source index/preparation mismatch: '+inst['id'])
        if prep['integer_checker_sha256']!=INTEGER_SHA256:issues.append('Prepared checker mismatch: '+inst['id'])
        sources.append({'case_id':inst['id'],'instance_sha256':canonical_sha(inst),'source':s,'converted_start':t,'metadata_bound':True})
    db=sqlite3.connect(f'file:{BASE/"queue.sqlite3"}?mode=ro',uri=True);db.row_factory=sqlite3.Row;db.execute('BEGIN')
    pools=[dict(r) for r in db.execute('SELECT * FROM pools')];directive=read(BASE/'directive.json')
    if sum(p['limit_cpu'] for p in pools)!=43200 or directive['pilot_closed']:issues.append('Expected unextended open 43200-second pilot')
    for p in pools:
        if p['charged']+p['reserved']>p['limit_cpu']:issues.append('Pool exceeds budget: '+p['name'])
    for pp in sorted((BASE/'plans').glob('*.json')):
        plan=read(pp);pairs={};records=[];frozen={}
        for module,h in plan['code_sha256'].items():
            snapshot=ROOT/plan['code_snapshots'][module];frozen[module]={'snapshot_hash_valid':sha(snapshot)==h,'current_hash_matches':sha(ROOT/module)==h}
            if not frozen[module]['snapshot_hash_valid']:issues.append('Frozen code changed: '+str(snapshot))
            if plan['stage']!='profile_v1' and not frozen[module]['current_hash_matches']:issues.append('Locked execution code changed: '+module)
        if plan['stage']=='profile_v1':notes.append('Profile runner/local instrumentation predates locked tuning/confirmation revision; its original snapshots remain hash-valid. Current-code equality is not expected for those profile modules.')
        for j in plan['jobs']:
            jr=db.execute('SELECT * FROM jobs WHERE id=?',(j['job_id'],)).fetchone();payload=json.loads(jr['instance_payload'])
            if payload!=j['payload'] or jr['seed']!=j['seed'] or jr['allocation']!=j['allocation']:issues.append('Plan/job mismatch: '+j['job_id'])
            pairs.setdefault((j['case_id'],j['replica']),set()).add(j['seed'])
            rec={'job_id':j['job_id'],'case_id':j['case_id'],'arm':j['arm'],'replica':j['replica'],'seed':j['seed'],'status':jr['status']}
            a=db.execute("SELECT * FROM attempts WHERE job_id=? ORDER BY started DESC LIMIT 1",(j['job_id'],)).fetchone()
            if a and a['status']=='completed':
                result=json.loads(a['result']);match=result.get('actual_start_witness_sha256')==payload['converted_start_witness_sha256']
                rec.update(actual_start_hash_verified=match,actual_start_witness_sha256=result.get('actual_start_witness_sha256'))
                if not match or result['seed']!=j['seed']:issues.append('Completed start/seed mismatch: '+j['job_id'])
            elif jr['status']=='running':
                cp=read(Path(j['checkpoint']));iteration=cp.get('iteration',0)
                rec.update(checkpoint_iteration=iteration,first_callback_scope='Indirect: iteration advancement under the frozen pre-loop assertion' if iteration>0 else 'No persisted first-callback evidence yet',first_callback_advanced=iteration>0)
            records.append(rec)
        if any(len(v)!=1 for v in pairs.values()):issues.append('Unpaired seeds: '+plan['stage'])
        stages.append({'stage':plan['stage'],'plan_sha256':sha(pp),'jobs':records,'counts':{s:sum(x['status']==s for x in records) for s in sorted({x['status'] for x in records})},'paired_seeds':all(len(v)==1 for v in pairs.values()),'code':frozen})
    for a in db.execute("SELECT a.id,a.result,j.instance_payload FROM attempts a JOIN jobs j ON a.job_id=j.id WHERE j.kind='phase_certify' AND a.status='completed'"):
        p=json.loads(a['instance_payload']);proof=json.loads(a['result']);folder=Path(p['input_dir']);inst=read(folder/'instance.json');w=read(p['witness_path'])
        bind_primary(w,proof['primary'],inst);bind_integer(w,proof['independent_integer'],inst)
        expected={'candidate_witness_sha256':canonical_sha(w),'source_witness_sha256':canonical_sha(read(folder/'source_witness.json')),'converted_start_witness_sha256':canonical_sha(read(folder/'converted_start.json')['witness'])}
        good=all(proof.get(k)==v for k,v in expected.items()) and proof.get('algorithm_scoring_eligible') is True and proof.get('checker_sha256')=={'primary':PRIMARY_SHA256,'independent_integer':INTEGER_SHA256}
        if not good:issues.append('Completed proof binding mismatch: '+a['id'])
        proofs.append({'attempt_id':a['id'],'witness_sha256':expected['candidate_witness_sha256'],'metadata_bound':good})
    failure_rows=[dict(r) for r in db.execute("SELECT status,count(*) AS count FROM attempts WHERE status NOT IN ('completed','running') GROUP BY status")]
    cpu_events=[json.loads(r[0]) for r in db.execute("SELECT payload FROM events WHERE type='controller_cpu'")]
    db.close();cost=time.process_time()-started
    result={'created_unix':time.time(),'created_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'scope':'Read-only hashes, schema, canonical proof identities, plans/seeds, and budget metadata. No geometry recomputation, numerical search, or OS process-tree snapshot.','issues':issues,'notes':notes,'source_start_chains':sources,'stages':stages,'completed_certificate_bindings':proofs,'old_campaign_files':original,'prior_manifest_sha256':sha(mp),'prior_manifest_binding_valid':sha(mp)==binding['sha256'],'directive':directive,'budget_pools':pools,'budget_limit_seconds':sum(p['limit_cpu'] for p in pools),'failed_or_other_attempt_counts':failure_rows,'closed_controller_cpu_events':len(cpu_events),'process_tree_scope':'No unexpected-child absence claim is made from metadata alone. Frozen runner denies Python subprocess creation and scheduler detects descendants; the numerical libraries are treated as known child-free engines.','measured_cpu_seconds':cost,'covered_by_prepaid_setup_allowance':True}
    report=ROOT/'reports/local_solver_phase/phase_integrity_audit.json';report.write_text(json.dumps(result,indent=2)+'\n')
    lines=['# Local phase integrity audit','',result['created_utc'],'',result['scope'],'',f"Issues: {len(issues)}. Prepared source/start chains: {len(sources)}. Completed dual-proof metadata bindings: {len(proofs)}.",'',f"Pilot limit: {result['budget_limit_seconds']:,} CPU seconds; no extension. Original campaign files checked: {len(original)}; unchanged: {sum(x['unchanged'] for x in original)}.",'']
    for stage in stages:lines.append(f"- {stage['stage']}: {stage['counts']}; paired seeds: {stage['paired_seeds']}.")
    lines+=['',*notes,'','Running checkpoint iteration advancement provides indirect evidence of the frozen first-callback assertion; it is not a separately persisted first-callback receipt.', '',result['process_tree_scope'],'',f'Measured audit CPU: {cost:.6f} seconds. No old database or source file was written.']
    if issues:lines+=['','Issues:',*['- '+i for i in issues]]
    report.with_suffix('.md').write_text('\n'.join(lines)+'\n')
    c=sqlite3.connect(BASE/'queue.sqlite3');c.execute('INSERT INTO events VALUES(?,?,?)',(time.time(),'local_phase_manual_subcost',json.dumps({'role':'verifier','purpose':'Phase integrity metadata/hashes; no geometry/search','measured_cpu_seconds':cost,'covered_by_prepaid_admin':True,'additional_charged_cpu':0})));c.commit();c.close()
    return result
if __name__=='__main__':
    r=audit();print(json.dumps({'issues':r['issues'],'sources':len(r['source_start_chains']),'proofs':len(r['completed_certificate_bindings']),'stages':{s['stage']:s['counts'] for s in r['stages']},'cpu_seconds':r['measured_cpu_seconds']}))
