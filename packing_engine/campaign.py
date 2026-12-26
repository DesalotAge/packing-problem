"""Persistent successive-halving research campaign, with explicit eligibility gates."""
import hashlib
import json
import math
import os
from pathlib import Path
import time

from . import budget, scheduler, reporting
from .verify import compare_bound


def initialize(root):
    root=Path(root).resolve()
    db=budget.initialize(root/'results/queue.sqlite3')
    # Explicit conservative allowance for initial hardware inspection, imports,
    # development tests and source parsing before the persistent queue existed.
    with budget.transaction(db):
        if not db.execute("SELECT 1 FROM events WHERE type='infrastructure_allowance'").fetchone():
            db.execute("UPDATE pools SET charged=charged+600 WHERE name='admin'")
            db.execute("INSERT INTO events VALUES (?,?,?)",(time.time(),'infrastructure_allowance',json.dumps({'charged_cpu':600,'type':'conservative allowance; not measured CPU'})))
    return db


def completed(db, job, result, root):
    root=Path(root)
    if job['kind']=='certify':
        instance=job['instance']['canonical_instance']; ident=instance['id']
        folder=Path(job['instance']['witness_path']).parent
        scheduler.atomic_json(folder/'certificate.json',result)
        valid=result.get('valid',False) and result.get('canonical_binding_valid',False)
        comparison=compare_bound(result['objective'],instance['benchmark']['interval'],instance['objective']) if valid else {}
        improvement=comparison.get('strictly_better_than_entire_interval',False)
        assessment={'instance_id':ident,'valid':valid,'category':'B' if improvement else 'D',
            'witness_sha256':result.get('witness_sha256'),'certified_objective':result.get('objective'),
            'comparison':comparison,'novelty_verified':False,
            'reason':'Exact admissibility is separate from record novelty. Fresh independent source comparison remains required.',
            'source_url':instance['benchmark']['source_url'],'benchmark':instance['benchmark'],
            'certificate_job_id':job['id']}
        scheduler.atomic_json(folder/'assessment.json',assessment)
        if valid:
            from .verify import render_svg
            witness=json.loads(Path(job['instance']['witness_path']).read_text())
            render_svg(witness,folder/'configuration.svg')
        return
    if job['kind']!='search' or 'witness' not in result:return
    instance=job['instance']; objective=result.get('objective')
    try:
        comparison=compare_bound(str(objective),instance['benchmark']['interval'],instance['objective'])
        improvement=comparison.get('strictly_better_than_entire_interval',False)
    except (ValueError,KeyError,TypeError): improvement=False
    # Certify every putative record and a reproducible sample of ordinary results.
    sample=job['round']==0 or int(hashlib.sha256(instance['id'].encode()).hexdigest()[:8],16)%40==0
    if not improvement and not sample:return
    folder=root/'results/certified'/f"{instance['id']}-round-{job['round']}-seed-{job['seed']}"
    scheduler.atomic_json(folder/'witness.json',result['witness'])
    scheduler.atomic_json(folder/'experiment.json',{'job':{k:v for k,v in job.items() if k!='payload'},'result':result})
    cert_instance={'id':instance['id']+f"-cert-r{job['round']}-s{job['seed']}",'canonical_instance':instance,
                   'witness_path':str(folder/'witness.json')}
    # Screening measured <3 CPU seconds for exact circle checks near n=1000.
    # Keep ample quadratic-growth headroom without spending a two-minute
    # conservative reservation on every candidate. Polygon interval checks
    # retain their original allowance; timeouts remain failures, never proofs.
    cert_allocation=30 if instance['family'].startswith('circles_') else 120
    budget.enqueue(db,cert_instance,-job['round']-1,cert_allocation,kind='certify',pool='certification')


def gate(root,workers=2):
    root=Path(root).resolve(); db=initialize(root)
    instances=reporting.read_catalog(root)
    eligible=[i for i in instances if i['family'] in ('circles_in_circle','circles_in_square') and i.get('radii_mode')=='equal']
    chosen=[]
    for family in ('circles_in_circle','circles_in_square'):
        items=[i for i in eligible if i['family']==family]
        if items:chosen.append(min(items,key=lambda i:i['n']))
    if len(chosen)<2:raise RuntimeError('Two published equal-circle seeds required for pipeline gate')
    for instance in chosen:budget.enqueue(db,instance,0,12)
    scheduler.run(root/'results/queue.sqlite3',root,workers=workers,on_complete=completed,phase='phase 1 end-to-end gate')
    rows=db.execute("SELECT a.result FROM attempts a JOIN jobs j ON a.job_id=j.id WHERE j.round=0 AND j.kind='search' AND a.status='completed'").fetchall()
    certs=db.execute("SELECT a.result FROM attempts a JOIN jobs j ON a.job_id=j.id WHERE j.kind='certify' AND a.status='completed'").fetchall()
    okay=len(rows)>=2 and len(certs)>=2 and all(json.loads(r[0]).get('valid') and json.loads(r[0]).get('canonical_binding_valid') for r in certs)
    scheduler.atomic_json(root/'results/infrastructure_gate.json',{'passed':okay,'timestamp':time.time(),'search_results':len(rows),'certificates':len(certs),
          'note':'Run unit/integration tests independently as well; this gate validates real published-seed search/certification.'})
    reporting.export(db,root,'phase 1 validated' if okay else 'phase 1 gate failed')
    db.close()
    if not okay:raise RuntimeError('Real-data end-to-end gate failed; long campaign prohibited')


def run(root,workers=None):
    root=Path(root).resolve(); os.chdir(root)
    directive_path=root/'results/final_checkpoint_directive.json'
    directive=json.loads(directive_path.read_text()) if directive_path.exists() else {}
    if directive.get('shutdown_confirmed'):
        raise RuntimeError('This campaign is finalized. New optimization requires explicit authorization and a new campaign plan.')
    final_round=int(directive.get('final_research_round',4))
    if final_round not in (1,2,3,4):
        raise ValueError('Invalid final research round in checkpoint directive')
    marker=root/'results/infrastructure_gate.json'
    if not marker.exists() or not json.loads(marker.read_text()).get('passed'):
        raise RuntimeError('Run and pass `python -m packing_engine gate` before campaign')
    from .search import supported
    frozen=root/'catalog/frozen_instances.jsonl'
    if not frozen.exists():
        import shutil
        shutil.copyfile(root/'catalog/instances.jsonl',frozen)
    db=initialize(root); instances=reporting.read_catalog(root)
    eligible=[i for i in instances if supported(i)]
    excluded=[{'id':i['id'],'reason':'No supported numerical adapter for canonical definition'} for i in instances if not supported(i)]
    scheduler.atomic_json(root/'reports/search_eligibility.json',{'eligible':len(eligible),'excluded':excluded})
    plan=[stage for stage in [(1,600,90),(2,150,600),(3,30,3600),(4,8,54000)] if stage[0]<=final_round]
    for round_number,slots,allocation in plan:
        marker=root/f'reports/round_{round_number}.json'
        if marker.exists() and json.loads(marker.read_text()).get('completed'):continue
        round_jobs=db.execute("SELECT j.*,coalesce(j.instance_payload,i.payload) AS payload FROM jobs j JOIN instances i ON i.id=j.instance_id WHERE j.round=? AND j.kind='search' ORDER BY j.created",(round_number,)).fetchall()
        if round_jobs:
            # Resume the committed plan, including exact per-job input snapshots.
            # Recomputing promotion here could silently add different instances.
            selected_by_id={};allocations={};counts={}
            for job in round_jobs:
                ident=job['instance_id'];selected_by_id.setdefault(ident,json.loads(job['payload']))
                allocations[ident]=allocations.get(ident,0)+job['allocation']
                counts[ident]=counts.get(ident,0)+1
            selected=list(selected_by_id.values())
            old_plan=json.loads(marker.read_text()) if marker.exists() else {}
            decision=old_plan.get('decision',{'selected':list(selected_by_id),'recovered_from_committed_jobs':True})
            allocation=min(allocations.values());replicas=max(counts.values())
        elif round_number==1:
            # Interleave families so initial feedback is not delayed behind all
            # large-circle jobs; seeds/ordering remain completely deterministic.
            groups={g:[i for i in eligible if i.get('group')==g] for g in sorted({i.get('group','?') for i in eligible})}
            selected=[]
            while any(groups.values()) and len(selected)<slots:
                for group in groups.values():
                    if group and len(selected)<slots:selected.append(group.pop(0))
            decision={'eligible':len(eligible),'selected':[i['id'] for i in selected]}
        else:
            from .evidence import supplement,prepare_seed_checkpoint
            revised,changes=supplement(root,instances)
            # The original catalogue is immutable at frozen_instances.jsonl;
            # the required main catalogue now reflects the strongest known data.
            catalog_path=root/'catalog/instances.jsonl'
            temporary=catalog_path.with_suffix('.jsonl.tmp')
            temporary.write_text(''.join(json.dumps(i,sort_keys=True)+'\n' for i in revised))
            temporary.replace(catalog_path)
            scheduler.atomic_json(root/f'catalog/round_{round_number}_evidence.json',{
                'frozen_catalog_sha256':hashlib.sha256((root/'catalog/frozen_instances.jsonl').read_bytes()).hexdigest(),
                'active_catalog_sha256':hashlib.sha256(catalog_path.read_bytes()).hexdigest(),'changes':changes})
            promoted,decision=reporting.promote(db,round_number-1,slots,{i['id']:i for i in revised})
            selected=[r['instance'] for r in promoted]
            decision['method_updates']=[]
            for instance in selected:
                if instance['n']<=20 and instance['family'] in ('squares_in_square','polygons_in_circle','polygons_in_square','polygons_in_polygon'):
                    instance['search_method']='joint_angle_slsqp'
                    decision['method_updates'].append({'instance_id':instance['id'],'method':'joint_angle_slsqp',
                        'evidence':'reports/nonlinear_polygon_pilot.json: six paired source-checkpoint starts, all improved over baseline; all witnesses independently valid. Generalization beyond pilot shapes remains experimental.'})
                elif instance['family']=='circles_in_circle' and instance.get('radii_mode')=='equal':
                    instance['search_method']='lp-backtracking-v1'
                    instance['lp_backtracking_enabled']=True
                    decision['method_updates'].append({'instance_id':instance['id'],'method':'lp-backtracking-v1',
                        'operator_schedule':'original mixed schedule',
                        'evidence':'reports/lp_backtracking_pilot.json: all18 exact certificates passed; mixed backtracking improved639 and926 in both paired seeds beyond prior exact certified bounds, while baseline did not;488 tied. Generalization remains experimental. LP-only is not adopted.'})
            decision['supplemental_evidence_changes']=changes
            decision['checkpoint_archives']=[]
            for instance in selected:
                archived=prepare_seed_checkpoint(root,instance,round_number)
                if archived:decision['checkpoint_archives'].append(archived)
        if not selected:
            scheduler.atomic_json(marker,{'completed':True,'decision':decision,'reason':'No evidence-supported promotions'})
            continue
        # Allocation is clipped to available conservative ledger, including retries.
        if not round_jobs:
            pool=db.execute("SELECT * FROM pools WHERE name='search'").fetchone()
            available=pool['limit_cpu']-pool['charged']-pool['reserved']
            allocation=min(allocation,math.floor(available/len(selected)))
            if allocation<5:break
            # A worker-count multiple of independent seeds keeps every core
            # useful even with fewer finalists; total per-instance CPU is fixed.
            replicas=(workers or max(1,(os.cpu_count() or 2)-1)) if round_number==4 else 1
            replicas=min(replicas,max(1,math.floor(allocation/5)))
            per_attempt=math.floor(allocation/replicas);allocation=per_attempt*replicas
            budget.enqueue_many(db,[{'instance':instance,'round_number':round_number,
                'allocation':per_attempt,'replica':replica}
                for replica in range(replicas) for instance in selected])
        scheduler.atomic_json(marker,{'completed':False,'decision':decision,'cpu_allocation_per_instance':allocation,'replicas':replicas})
        print(json.dumps({'round':round_number,'instances':len(selected),'cpu_seconds_each':allocation}),flush=True)
        scheduler.run(root/'results/queue.sqlite3',root,workers=workers,stop_file=root/'results/STOP',on_complete=completed,phase=f'round {round_number}')
        if (root/'results/STOP').exists():
            reporting.export(db,root,f'round {round_number} stopped; resumable');db.close();return
        incomplete=db.execute("SELECT count(*) FROM jobs WHERE round=? AND status IN ('queued','running')",(round_number,)).fetchone()[0]
        record={'completed':not incomplete,'decision':decision,'cpu_allocation_per_instance':allocation,
                'operator_statistics':{},'operator_statistics_by_group':{},'hypotheses':[],
                'operator_statistics_caveat':'Raw size gains combine different objectives and sizes. Use group-level benchmark-normalized gains and matched pilots for interpretation.'}
        for r in reporting.ranked(db,round_number):
            for operator,s in r['result'].get('operators',{}).items():
                target=record['operator_statistics'].setdefault(operator,{'attempts':0,'improvements':0,'cpu_seconds':0.,'size_gain':0.})
                for k in target:target[k]+=s.get(k,0)
                scoped=record['operator_statistics_by_group'].setdefault(r['group'],{}).setdefault(operator,
                    {'attempts':0,'improvements':0,'cpu_seconds':0.,'benchmark_normalized_gain':0.})
                for k in ('attempts','improvements','cpu_seconds'):scoped[k]+=s.get(k,0)
                # Circle-square internals optimize half-side; public bounds use L.
                objective_scale=2 if r['family']=='circles_in_square' else 1
                scoped['benchmark_normalized_gain']+=objective_scale*s.get('size_gain',0)/max(abs(r['benchmark']),1e-30)
        for op,stats in record['operator_statistics'].items():
            if stats['improvements']:
                record['hypotheses'].append({'operator':op,'observed_gain_per_cpu':stats['size_gain']/max(stats['cpu_seconds'],1e-12),
                    'interpretation':'Descriptive yield only; operator order and configuration difficulty confound causal comparisons.'})
        scheduler.atomic_json(marker,record);reporting.export(db,root,f'round {round_number} finished')
        if incomplete:break
    reporting.export(db,root,'search tournament finished; final source audit pending')
    db.close()
