"""Read-only research analysis and exports; never starts an optimizer.

Numerical objectives and rigorously certified bounds occupy different columns.
Historical certificates are consumed as established evidence, not rerun.
"""
from collections import Counter, defaultdict
from datetime import datetime, timezone
from fractions import Fraction
import csv
import hashlib
import json
from pathlib import Path
import sqlite3
import time


def read(path):
    return json.loads(Path(path).read_text())


def write(path, value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value,indent=2,sort_keys=True)+'\n')


def best(items, value, sense):
    return (min if sense=='minimize' else max)(items,key=lambda x:Fraction(str(value(x)))) if items else None


def canonical_attempt(instance):
    if 'canonical_instance' in instance:return canonical_attempt(instance['canonical_instance'])
    return instance.get('pilot_origin_instance',instance.get('canonical_instance_id',instance['id']))


def export(root='.'):
    started=time.process_time();root=Path(root).resolve()
    catalog={x['id']:x for x in map(json.loads,(root/'catalog/instances.jsonl').read_text().splitlines())}
    frozen={x['id']:x for x in map(json.loads,(root/'catalog/frozen_instances.jsonl').read_text().splitlines())}
    inventory=read(root/'reports/final_certificate_inventory.json')
    historical={x['canonical_id']:x for x in inventory['historical_round1_records']}
    novelty_path=root/'reports/final_novelty_assessment.json'
    novelty=read(novelty_path).get('records_by_id',{}) if novelty_path.exists() else {}
    early=defaultdict(list)
    for name in ('operator_pilot','square_pilot','nonlinear_polygon_pilot','tiling_initializer_pilot','tiling_joint_pilot','diagram_seed_pilot'):
        path=root/'reports'/(name+'.json')
        if not path.exists():continue
        report=read(path)
        for j,run in enumerate(report.get('runs',[report])):
            ident=run.get('instance_id')
            if name=='tiling_initializer_pilot':ident='tri-in-cir-'+str(run['n'])
            if name=='tiling_joint_pilot':ident='tri-in-cir-12'
            if ident not in catalog:raise ValueError('Unmapped early experiment: '+name)
            cpu=next((run[k] for k in ('cpu_seconds','search_cpu_seconds','process_cpu_seconds') if k in run),None)
            early[ident].append({'source':str(path.relative_to(root))+'#/runs/'+str(j) if 'runs' in report else str(path.relative_to(root)),
                'reported_cpu_seconds':cpu,'objective':run.get('final_objective',run.get('objective')),'seed':run.get('seed'),
                'checkpoint':run.get('checkpoint'),'method':run.get('method',name)})
    certificates=defaultdict(list)
    for x in inventory['witnesses']:
        if x['proof_valid'] and x['canonical_binding_valid'] and x['proof_identity_hashes_match'] and x['canonical_hash_binding_valid']:
            certificates[x['canonical_id']].append(x)
    db=sqlite3.connect('file:'+str(root/'results/queue.sqlite3')+'?mode=ro',uri=True);db.row_factory=sqlite3.Row
    round2_states={r['instance_id']:r['status'] for r in db.execute("SELECT instance_id,status FROM jobs WHERE kind='search' AND round=2")}
    attempts=defaultdict(list);unmapped=[]
    for r in db.execute('SELECT a.*,j.kind,j.round,j.seed,j.instance_payload,j.instance_id,j.pool FROM attempts a JOIN jobs j ON j.id=a.job_id ORDER BY a.started'):
        a=dict(r);a['instance']=json.loads(a.pop('instance_payload'));a['result']=json.loads(a['result']) if a['result'] else None
        ident=canonical_attempt(a['instance'])
        if ident not in catalog:
            matches=[k for k,i in catalog.items() if all(i.get(f)==a['instance'].get(f) for f in ('family','n','definition'))]
            if len(matches)==1:ident=matches[0]
        if ident not in catalog:unmapped.append({'attempt_id':a['id'],'job_instance':a['instance_id'],'mapped_id':ident,'kind':a['kind']})
        attempts[ident].append(a)
    rows=[];method_groups=defaultdict(lambda:{'attempts':0,'measured_cpu_seconds':0.,'charged_cpu_seconds':0.,'positive_gain_attempts':0,'normalized_gain_sum':0.,'instances':set()})
    for ident,i in sorted(catalog.items(),key=lambda p:(p[1]['group'],p[1]['n'],p[0])):
        aa=attempts[ident];sense=i['objective'];direction=1 if sense=='minimize' else -1
        numerical=[a for a in aa if a['status']=='completed' and a['kind'] in ('search','supplementary_search','pilot_search','isolated_replay') and a['result'] and 'objective' in a['result']]
        rr={r:best([a for a in numerical if a['kind']=='search' and a['round']==r],lambda a:a['result']['objective'],sense) for r in (1,2)}
        # Supplementary L cases were screened separately, not retroactively inserted into Round1.
        supplement=best([a for a in numerical if a['kind']=='supplementary_search'],lambda a:a['result']['objective'],sense)
        cc=certificates[ident];c1=best([c for c in cc if c['source_round']==1],lambda c:c['exact_objective'],sense)
        c2=best([c for c in cc if c['source_round']==2],lambda c:c['exact_objective'],sense)
        final=best(cc,lambda c:c['exact_objective'],sense);num=best(numerical,lambda a:a['result']['objective'],sense)
        novel=novelty.get(ident,{})
        original=frozen[ident]['benchmark'];interval=novel.get('comparison_interval') or i['benchmark']['interval']
        benchmark=Fraction(interval['lower' if sense=='minimize' else 'upper'])
        gain=direction*(benchmark-Fraction(final['exact_objective'])) if final else None
        rel=gain/abs(benchmark) if gain is not None and benchmark else None
        history=historical.get(ident);current_A=[c for c in cc if c['current_A']]
        if history:
            r2gain=c2 is not None and direction*(Fraction(history['exact_objective'])-Fraction(c2['exact_objective']))>0
            outcome='Round 1 record further improved by Round 2' if r2gain else 'Round 1 record; no certified Round 2 improvement'
        elif any(c['source_round']==2 for c in current_A):outcome='New record instance discovered in Round 2'
        else:outcome='Neither round established a published-record improvement'
        folder=root/'results/final_catalog'/ident;folder.mkdir(parents=True,exist_ok=True)
        write(folder/'instance.json',i)
        witness_links={}
        for label,a in [('round1',rr[1]),('round2',rr[2]),('supplementary',supplement),('best_numerical',num)]:
            if a and a['result'].get('witness'):
                p=folder/(label+'_witness.json');write(p,a['result']['witness']);witness_links[label]=str(p.relative_to(root))
        write(folder/'attempts.json',[{k:v for k,v in a.items() if k!='result'}|{'result_summary':None if not a['result'] else {k:a['result'].get(k) for k in ('objective','round_start_objective','objective_gain','method','operators','seed','cpu_seconds','total_search_cpu_seconds')}} for a in aa])
        write(folder/'early_unqueued_experiments.json',early[ident])
        module='packing_engine.verify_l_container_v1' if i['family']=='polygons_in_nonconvex' else 'packing_engine.verify'
        proof_folder=final['folder'] if final else ''
        proof_readme=proof_folder+'/README.md' if proof_folder and (root/proof_folder/'README.md').exists() else ''
        final_coordinate_path=''
        if final:
            base,_,pointer=final['witness_paths'][0].partition('#')
            saved=read(root/base)
            if pointer:
                for part in pointer.lstrip('/').split('/'):
                    part=part.replace('~1','/').replace('~0','~')
                    saved=saved[int(part)] if isinstance(saved,list) else saved[part]
            digest=hashlib.sha256(json.dumps(saved,sort_keys=True,separators=(',',':')).encode()).hexdigest()
            if digest!=final['witness_sha256']:raise ValueError('Selected certificate witness hash mismatch')
            dest=folder/'best_certified_witness.json';write(dest,saved)
            final_coordinate_path=str(dest.relative_to(root))
        final_source_audited=bool(final and novel.get('priority_supported') and final['witness_sha256']==novel.get('witness_sha256'))
        recipe=f'''# {ident}: saved-result reproduction

This entry exports existing experiment data; no new search is run. Numerical witnesses are not automatically certified.

Canonical definition: [instance.json](instance.json). All local job seeds, immutable input snapshots and measured CPU are in [attempts.json](attempts.json). Full historical results remain in `results/all_attempts.jsonl` and `results/queue.sqlite3`.

Best certified dossier: `{proof_folder or 'none'}`. Its recorded proof is established evidence; rerunning it is optional. {'Follow `'+proof_readme+'` for the minimal standalone check and any numerical replay.' if proof_readme else 'No standalone dossier README is available for this entry; use the canonical checker API below.'}

From the project root, for any selected saved witness:

```python
import json
from {module} import verify_instance
instance = json.load(open('results/final_catalog/{ident}/instance.json'))
witness_path = {repr(final_coordinate_path or witness_links.get('best_numerical',''))}
# A numerical candidate can fail; a saved certificate is reported separately.
witness = json.load(open(witness_path))
print(verify_instance(witness, instance))
```

This does not authorize restarting the finalized campaign. Recorded search parameters are in the immutable attempts and linked method log. See `METHODS_AND_EXPERIMENTS.md` and `results/campaign_environment.json` for dependencies, algorithms, source snapshots and CPU-budget limitations.
'''
        (folder/'REPRODUCE.md').write_text(recipe)
        attributed=[]
        if final:
            digest=final['witness_sha256']
            for a in numerical:
                w=a['result'].get('witness')
                if w and hashlib.sha256(json.dumps(w,sort_keys=True,separators=(',',':')).encode()).hexdigest()==digest:
                    attributed.append(a['instance'].get('search_method',a['result'].get('method','original mixed search')))
            if not attributed:
                dossier=root/final['folder']
                experiment=next((p for p in (dossier/'search_experiment.json',dossier/'experiment.json') if p.exists()),None)
                if final['provenance_stage']=='reproduction':attributed=['unchanged published configuration reproduction']
                elif experiment:
                    e=read(experiment);job=e.get('job') or {};origin=job.get('instance') or job.get('payload') or {}
                    method=origin.get('search_method',(e.get('result') or {}).get('method','original mixed search'))
                    if job.get('method') and job['method']!=method:method+=' (arm: '+job['method']+')'
                    if (dossier/'contraction_proof.json').exists():method+=' + exact rational contraction'
                    attributed=[method]
                else:attributed=[final['provenance_stage']+' certified construction; see dossier transformation provenance']
        row={'instance_id':ident,'scope':'benchmarked computational instance','family':i['family'],'group':i['group'],'n':i['n'],'objective_sense':sense,'objective_quantity':i['objective_quantity'],
             'radii_mode':i.get('radii_mode',''),'shape_definition':json.dumps(i.get('shape',{}),sort_keys=True),'container_shape_definition':json.dumps(i.get('container_shape',{}),sort_keys=True),'normalization':i['normalization'],
             'original_published_bound':original['value'],'original_source':original['source_url'],'original_snapshot_timestamp':frozen[ident].get('source_timestamp',''),
             'comparison_interval_lower':interval['lower'],'comparison_interval_upper':interval['upper'],'comparison_source':';'.join(novel.get('source_urls',[])) or i['benchmark']['source_url'],
             'round1_numerical_objective':rr[1]['result']['objective'] if rr[1] else '', 'round1_certified_bound_exact':c1['exact_objective'] if c1 else '',
             'round1_historical_record_exact':history['exact_objective'] if history else '',
             'round2_numerical_objective':rr[2]['result']['objective'] if rr[2] else '', 'round2_certified_bound_exact':c2['exact_objective'] if c2 else '',
             'round2_status':round2_states.get(ident,'not selected'),
             'supplementary_numerical_objective':supplement['result']['objective'] if supplement else '',
             'best_numerical_objective':num['result']['objective'] if num else '', 'final_certified_bound_exact':final['exact_objective'] if final else '',
             'absolute_improvement_vs_comparison_exact':str(gain) if gain is not None else '', 'relative_improvement_vs_comparison':float(rel) if rel is not None else '',
             'two_round_outcome':outcome,'historical_round1_record':bool(history),'current_source_audited_record':bool(current_A),
             'best_method':'; '.join(dict.fromkeys(attributed)) or (num['instance'].get('search_method',num['result'].get('method','original mixed search')) if num else ''),
             'total_attempts':len(aa)+len(early[ident]),'queued_worker_attempts':len(aa),'numerical_attempts':len(numerical)+len(early[ident]),'measured_job_cpu_seconds':sum(a['measured_cpu'] for a in aa),'charged_job_cpu_seconds':sum(a['charged_cpu'] for a in aa),
             'additional_early_unqueued_runs':len(early[ident]),'total_worker_attempts_and_early_runs':len(aa)+len(early[ident]),
             'known_early_unqueued_cpu_seconds':sum(x['reported_cpu_seconds'] or 0 for x in early[ident]),
             'known_attributed_cpu_seconds':sum(a['measured_cpu'] for a in aa)+sum(x['reported_cpu_seconds'] or 0 for x in early[ident]),
             'round1_search_cpu_seconds':sum(a['measured_cpu'] for a in aa if a['kind']=='search' and a['round']==1),
             'round2_search_cpu_seconds':sum(a['measured_cpu'] for a in aa if a['kind']=='search' and a['round']==2),
             'early_runs_missing_individual_cpu':sum(x['reported_cpu_seconds'] is None for x in early[ident]),
             'early_experiment_evidence':str((folder/'early_unqueued_experiments.json').relative_to(root)),
             'attempt_count_scope':'Total includes queued worker attempts (search and certification) plus early unqueued runs; local iterations are not attempts.',
             'sum_attempt_wall_seconds':sum((a['finished']-a['started']) for a in aa if a['finished']),
             'geometric_certification':'exact/interval certificate, identity and canonical binding verified' if final else 'not certified',
             'novelty_status':(novel.get('classification') if final_source_audited else 'selected stronger certified witness pending its own source assessment') if current_A else novel.get('classification','no independently established record novelty'),
             'instance_novelty_classification':novel.get('classification','not assessed'),
             'source_audited_bound_exact':novel.get('exact_objective','') if novel.get('priority_supported') else '',
             'source_audited_witness_sha256':novel.get('witness_sha256','') if novel.get('priority_supported') else '',
             'final_certified_witness_source_audited':final_source_audited,
             'novelty_priority_supported':novel.get('priority_supported',False),'numerical_refinement_flag':novel.get('refinement_flag',''),
             'final_source_audit_timestamp':novel.get('source_snapshot_date',''),
             'round1_coordinates':witness_links.get('round1',''),'round2_coordinates':witness_links.get('round2',''),'best_numerical_coordinates':witness_links.get('best_numerical',''),
             'certified_coordinates':final_coordinate_path,'original_certified_coordinates':final['witness_paths'][0] if final else '', 'certificates':';'.join(final['certificate_paths']) if final else '',
             'historical_round1_dossier':history['folder'] if history else '', 'best_certified_dossier':proof_folder,
             'canonical_definition':str((folder/'instance.json').relative_to(root)),'attempts_and_seeds':str((folder/'attempts.json').relative_to(root)),
             'reproduction':str((folder/'REPRODUCE.md').relative_to(root)),
             'implementation':('packing_engine/l_container_search_v1.py' if i['family']=='polygons_in_nonconvex' else
                 'packing_engine/lp_backtracking_v1.py' if num and num['instance'].get('search_method')=='lp-backtracking-v1' else
                 'packing_engine/nonlinear_polygons.py' if num and num['instance'].get('search_method')=='joint_angle_slsqp' else 'packing_engine/search.py'),
             'method_documentation':'METHODS_AND_EXPERIMENTS.md'}
        rows.append(row)
        for a in numerical:
            method=a['instance'].get('search_method',a['result'].get('method','original mixed search'))
            key=(a['round'],a['kind'],i['group'],method);g=method_groups[key];g['attempts']+=1;g['instances'].add(ident)
            g['measured_cpu_seconds']+=a['measured_cpu'];g['charged_cpu_seconds']+=a['charged_cpu']
            change=direction*(float(a['result'].get('round_start_objective',a['result']['objective']))-float(a['result']['objective']))
            g['positive_gain_attempts']+=change>0;g['normalized_gain_sum']+=max(0,change)/max(abs(float(benchmark)),1e-100)
    # Finite formula scans without independent benchmark coverage are explicitly separate.
    scans=read(root/'reports/additional_formula_instances.json')
    for x in scans['additional_finite_rows']:
        prefix={'circles_in_square':'csq-','circles_in_circle':'cci-','squares_in_square':'squares-'}[x['family']]
        assert prefix+str(x['n']) not in catalog
        rows.append({'instance_id':prefix+str(x['n']),'scope':'unbenchmarked finite formula/diagnostic evaluation only','family':x['family'],'group':{'circles_in_square':'B','circles_in_circle':'A','squares_in_square':'F'}[x['family']],'n':x['n'],
                     'objective_sense':'minimize','objective_quantity':'container_radius' if x['family']=='circles_in_circle' else 'container_side',
                     'best_numerical_objective':x.get('numerical_formula_value',x.get('exact_container_radius',x.get('parameters',{}).get('numerical_side',''))),
                     'best_method':x['evaluation'],'geometric_certification':x['proof_status'],
                     'novelty_status':'not assessed: no independent benchmark','two_round_outcome':'Formula-only evaluation outside two-round queue',
                     'implementation':x['source_report'],'reproduction':x['source_report'],'total_attempts':0,'numerical_attempts':0})
    fields=list(dict.fromkeys(k for r in rows for k in r))
    with (root/'FINAL_RESULTS.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fields);w.writeheader();w.writerows(rows)
    groups=[]
    for (r,kind,group,method),data in sorted(method_groups.items()):
        groups.append({'round':r,'kind':kind,'group':group,'method':method,**data,'instances':sorted(data['instances'])})
    status=[dict(r) for r in db.execute("SELECT kind,round,status,count(*) count FROM jobs GROUP BY kind,round,status")]
    result={'generated_at':datetime.now(timezone.utc).isoformat(),'complete_round2':db.execute("SELECT count(*) FROM jobs WHERE kind='search' AND round=2 AND status!='completed'").fetchone()[0]==0,
            'benchmarked_instances':len(catalog),'additional_formula_only_instances':len(rows)-len(catalog),'unique_rows':len(rows),
            'outcomes':dict(Counter(r['two_round_outcome'] for r in rows)),'historical_round1_records':len(historical),'unmapped_attempts':unmapped,
            'method_groups':groups,'queue_status':status,'cpu_seconds':time.process_time()-started,
            'accounting_scope':'Per-instance job CPU excludes shared infrastructure/manual audit costs and unqueued pilots; final resource accounting supplies those without double counting. Attempt wall sums are not campaign elapsed wall time.'}
    write(root/'reports/final_results_analysis.json',result)
    print(json.dumps({k:result[k] for k in ('complete_round2','benchmarked_instances','additional_formula_only_instances','unique_rows','outcomes','cpu_seconds')}))
    return result


if __name__=='__main__':export()
