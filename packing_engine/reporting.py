"""Reproducible exports and conservative research classifications."""
import csv
import datetime
import hashlib
import json
import math
from fractions import Fraction
from pathlib import Path

from .budget import status
from .scheduler import atomic_json
from .verify import compare_bound


def read_catalog(root):
    return [json.loads(s) for s in (Path(root)/'catalog/instances.jsonl').read_text().splitlines() if s.strip()]


def external_experiments(root):
    """Include bounded adaptive pilots in exports without double-charging ledger."""
    records=[];measured=0.0
    names=('operator_pilot','square_pilot','nonlinear_polygon_pilot','structural_families',
           'tiling_initializer_pilot','tiling_joint_pilot','diagram_seed_pilot')
    for name in names:
        path=Path(root)/'reports'/f'{name}.json'
        if not path.exists():continue
        report=json.loads(path.read_text())
        cpu=report.get('measured_process_cpu_seconds',report.get('process_cpu_seconds',report.get('measured_search_cpu_seconds',0)))
        measured+=float(cpu or 0)
        rows=report.get('runs',[report])
        for index,row in enumerate(rows):
            records.append({'id':f'pilot:{name}:{index}','kind':'pilot','status':'reported',
                'source_report':str(path.relative_to(root)),'result':row,
                'measured_cpu':row.get('cpu_seconds',cpu if len(rows)==1 else None),
                'cpu_accounting':'Covered by infrastructure or explicit adaptive-pilot administrative allowance; no additional search-pool charge',
                'record_novelty_verified':False})
    return records,measured


def collect(db):
    records=[]
    versioned='instance_payload' in {r[1] for r in db.execute('PRAGMA table_info(jobs)')}
    payload='coalesce(j.instance_payload,i.payload)' if versioned else 'i.payload'
    for row in db.execute(f'''SELECT a.*,j.instance_id,j.round,j.seed,j.kind,j.pool,{payload} AS payload
        FROM attempts a JOIN jobs j ON a.job_id=j.id JOIN instances i ON j.instance_id=i.id
        ORDER BY a.started'''):
        row=dict(row)
        row['instance']=json.loads(row.pop('payload'))
        row['result']=json.loads(row['result']) if row['result'] else None
        records.append(row)
    return records


def ranked(db, round_number=None, instance_overrides=None, include_supplementary=False):
    best={};latest_instances={}
    for a in collect(db):
        accepted_kinds=('search','supplementary_search') if include_supplementary else ('search',)
        if a['kind'] not in accepted_kinds or a['status']!='completed' or not a['result'] or (round_number is not None and a['round']!=round_number): continue
        result=a['result']; instance=a['instance']
        latest_instances[a['instance_id']]=instance
        try:
            value=float(result['objective'])
            interval=instance['benchmark'].get('interval')
            bound=float((Fraction(interval['lower'])+Fraction(interval['upper']))/2) if interval else float(instance['benchmark']['value'])
            if not math.isfinite(value):continue
        except (KeyError,TypeError,ValueError):continue
        direction=1 if instance['objective']=='minimize' else -1
        gap=direction*(value-bound)/abs(bound)
        key=a['instance_id']
        history=result.get('history',[])
        initial=result.get('round_start_objective',value)
        gain=max(0,direction*(float(initial)-value))
        entry={'instance_id':key,'family':instance['family'],'group':instance.get('group','?'),
               'n':instance['n'],'objective':value,'benchmark':bound,'relative_gap':gap,
               'gain_per_cpu':gain/max(1,a['measured_cpu']),
               'signature':json.dumps(result.get('contact_signature'),sort_keys=True,separators=(',',':')),
               'strict_candidate':compare_bound(str(result['objective']),instance['benchmark']['interval'],instance['objective'])['strictly_better_than_entire_interval'],
               'has_seed':bool(instance.get('coordinates_path')),'attempt':a,'instance':instance,'result':result}
        if key not in best or direction*value<direction*best[key]['objective']:best[key]=entry
    # A refined benchmark must not make a numerically worse packing the winner.
    # Keep original inputs in attempt, while comparing best coordinates against
    # the latest completed experiment's canonical benchmark for this instance.
    for key,entry in best.items():
        instance=(instance_overrides or {}).get(key,latest_instances[key]);interval=instance['benchmark']['interval']
        bound=float((Fraction(interval['lower'])+Fraction(interval['upper']))/2)
        direction=1 if instance['objective']=='minimize' else -1
        entry.update(instance=instance,benchmark=bound,relative_gap=direction*(entry['objective']-bound)/abs(bound),
            strict_candidate=compare_bound(str(entry['objective']),interval,instance['objective'])['strictly_better_than_entire_interval'])
    return sorted(best.values(),key=lambda x:(x['relative_gap'],-x['gain_per_cpu']))


def promote(db, prior_round, slots, instance_overrides=None):
    rows=ranked(db,prior_round)
    if not rows:return [], {'reason':'No successful searchable results'}
    for r in rows:
        revised=(instance_overrides or {}).get(r['instance_id'])
        r['new_seed_available']=False
        if revised:
            r['new_seed_available']=bool((revised.get('coordinates_path') and revised.get('coordinates_path')!=r['instance'].get('coordinates_path'))
                or (revised.get('seed_state_path') and revised.get('seed_state_path')!=r['instance'].get('seed_state_path')))
            r['instance']=revised;r['has_seed']=bool(revised.get('coordinates_path'))
            interval=revised['benchmark']['interval']
            r['benchmark']=float((Fraction(interval['lower'])+Fraction(interval['upper']))/2)
            direction=1 if revised['objective']=='minimize' else -1
            r['relative_gap']=direction*(r['objective']-r['benchmark'])/abs(r['benchmark'])
            r['strict_candidate']=compare_bound(str(r['objective']),interval,revised['objective'])['strictly_better_than_entire_interval']
        r['selection_gap']=r['relative_gap']
        if r['new_seed_available']:
            seed_evidence=[e for e in r['instance'].get('supplemental_evidence',[]) if 'nominal_container_radius' in e]
            if seed_evidence:
                r['selection_gap']=min(r['selection_gap'],(float(seed_evidence[-1]['nominal_container_radius'])-r['benchmark'])/abs(r['benchmark']))
            if r['instance'].get('seed_state_objective') is not None:
                r['selection_gap']=min(r['selection_gap'],(float(r['instance']['seed_state_objective'])-r['benchmark'])/abs(r['benchmark']))
            if r['instance'].get('coordinates_seed_objective') is not None:
                r['selection_gap']=min(r['selection_gap'],(float(Fraction(r['instance']['coordinates_seed_objective']))-r['benchmark'])/abs(r['benchmark']))
    # Do not devote deep rounds to methods far from records or repeatedly stagnant.
    feasible=[r for r in rows if r['selection_gap']<=.02 and
              (prior_round==1 or r['gain_per_cpu']>1e-13 or r['new_seed_available'])]
    explore=max(1,math.ceil(slots*.1))
    selected=[]; seen_signatures=set(); family_counts={}
    while feasible and len(selected)<max(0,slots-explore):
        # Diversity affects selection without pretending graph hashes prove graph isomorphism.
        def score(r):
            return (r['selection_gap']+0.001*family_counts.get(r['group'],0)
                    +(.0005 if r['signature'] in seen_signatures else 0)
                    -.001*math.log1p(r['gain_per_cpu']*1e8)-(.0002 if r['has_seed'] else 0))
        chosen=min(feasible,key=score); feasible.remove(chosen); selected.append(chosen)
        seen_signatures.add(chosen['signature']); family_counts[chosen['group']]=family_counts.get(chosen['group'],0)+1
    # Explicit exploration across groups, deterministic, retaining near-record seeds.
    remaining=[r for r in rows if r not in selected]
    remaining.sort(key=lambda r:(family_counts.get(r['group'],0),r['relative_gap'],-r['gain_per_cpu']))
    selected+=remaining[:min(explore,slots-len(selected))]
    return selected, {'prior_round':prior_round,'successful_instances':len(rows),
         'promoted':[r['instance_id'] for r in selected], 'exploration_slots':min(explore,len(remaining)),
         'new_source_seed_instances':[r['instance_id'] for r in selected if r['new_seed_available']],
         'screening_rule':'relative gap <= 2%; after round 2 require current-round measured progress or a new source seed; an older record alone does not justify further exploitation',
         'factors':['record gap','gain per CPU second','contact signature diversity','published seed availability','continued progress']}


def export(db,root,phase='infrastructure'):
    root=Path(root); results=root/'results'; reports=root/'reports'
    results.mkdir(exist_ok=True); reports.mkdir(exist_ok=True)
    from .record_index import export_index
    export_index(root)
    attempts=collect(db); overrides=None
    if (root/'catalog/instances.jsonl').exists():
        from .evidence import supplement
        revised,_=supplement(root,read_catalog(root))
        overrides={instance['id']:instance for instance in revised}
    rows=ranked(db,instance_overrides=overrides,include_supplementary=True); totals=status(db)
    pilots,pilot_cpu=external_experiments(root)
    target=results/'all_attempts.jsonl'; temp=target.with_suffix('.tmp')
    temp.write_text(''.join(json.dumps(a,sort_keys=True)+'\n' for a in attempts+pilots));temp.replace(target)
    fields=['instance_id','family','n','objective','objective_exact','benchmark','relative_gap','gain_per_cpu','category','certified']
    certified={}
    for p in sorted((results/'certified').glob('*/assessment.json')):
        assessment=json.loads(p.read_text())
        ident=assessment.get('instance_id',p.parent.name)
        digest=assessment.get('witness_sha256')
        if not digest and (p.parent/'certificate.json').exists():
            digest=json.loads((p.parent/'certificate.json').read_text()).get('witness_sha256')
        certified[(ident,digest)]=assessment
        # Analytically derived, separately certified improvements need not be
        # floating-point search attempts. Display their strongest exact bound.
        if assessment.get('valid') and assessment.get('category')=='A' and assessment.get('certified_objective'):
            value=float(Fraction(assessment['certified_objective']))
            for row in rows:
                if row['instance_id']!=ident:continue
                direction=1 if row['instance']['objective']=='minimize' else -1
                if direction*value<direction*row['objective']:
                    witness_path=p.parent/'witness.json'
                    if not witness_path.exists():continue
                    witness=json.loads(witness_path.read_text())
                    actual_digest=hashlib.sha256(json.dumps(witness,sort_keys=True,separators=(',',':')).encode()).hexdigest()
                    if actual_digest!=digest:continue
                    row['objective']=value;row['relative_gap']=direction*(value-row['benchmark'])/abs(row['benchmark'])
                    row['result']={**row['result'],'witness':witness,'objective':value}
                    row['gain_per_cpu']=None
    rows.sort(key=lambda r:r['relative_gap'])
    with (results/'leaderboard.csv').open('w',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=fields);writer.writeheader()
        for r in rows:
            witness=r['result'].get('witness')
            digest=hashlib.sha256(json.dumps(witness,sort_keys=True,separators=(',',':')).encode()).hexdigest() if witness else None
            assessment=certified.get((r['instance_id'],digest),{})
            displayed={k:r[k] for k in fields if k in r}
            if assessment.get('valid') and assessment.get('certified_objective'):
                exact=assessment['certified_objective']
                from .exact_contraction import finite_decimal
                try:displayed['objective']=finite_decimal(Fraction(exact))
                except ValueError:displayed['objective']=exact
                displayed['objective_exact']=exact
            writer.writerow({**displayed,
               'category':assessment.get('category','B' if r['strict_candidate'] else 'D'),
               'certified':assessment.get('valid',False)})
    actual_events=[json.loads(r[0]) for r in db.execute("SELECT payload FROM events WHERE type='controller_cpu'")]
    actual=sum(e['self_cpu']+e['reaped_worker_cpu'] for e in actual_events)
    charged=sum(p['charged'] for p in totals['pools']);reserved=sum(p['reserved'] for p in totals['pools'])
    categories={c:len({ident for (ident,digest),a in certified.items() if a.get('category')==c}) for c in 'ABCD'}
    atomic_json(results/'status.json',{'phase':phase,'budget':totals,'measured_completed_controller_sessions_cpu':actual,
        'measured_external_experiment_cpu':pilot_cpu,
        'conservative_charged_cpu':charged,'reserved_cpu':reserved,'categories':categories,
        'updated_at':datetime.datetime.now(datetime.timezone.utc).isoformat()})
    body=f'''# Packing Discovery Engine — research status

Phase: **{phase}**. Updated {datetime.datetime.now(datetime.timezone.utc).isoformat()}.

No discovery is inferred from solver success. A: {categories['A']} independently certified, freshly source-checked record improvements; B: {categories['B']} assessed numerical improvements pending full certification/novelty; C: {categories['C']} certified reproductions; D: {categories['D']} other assessed constructions.

## CPU budget and execution

The absolute budget is 720,000 CPU seconds (200 CPU-hours), including a reserved 36,000 seconds for certification. Search receives 189 hours and controller/development allowance 1 hour. Every attempt is charged its full pre-reserved hard CPU cap; this upper bound deliberately exceeds actual consumption. Crashes and retries retain their charges. Completed controller sessions measured {actual/3600:.6f} CPU-hours including reaped children. Charged upper bound: {charged/3600:.6f} hours; active reservations: {reserved/3600:.6f} hours. Separately recorded adaptive pilots measured {pilot_cpu/3600:.6f} CPU-hours, already covered by administrative allowances rather than charged again. Incomplete-session actual CPU is not silently counted as zero: see attempt samples and conservative ledger.

Queue status: `{json.dumps(totals['jobs'],sort_keys=True)}`. Persistent WAL queue: `results/queue.sqlite3`. Deterministic per-instance/round seeds and atomic checkpoints are retained.

## Methods and verification

Circle search combines sparse sequential linear programming, soft-overlap L-BFGS continuation, compression, perturb-and-polish, boundary rearrangements, contact-cluster rotations, annealing proposals and removal/reinsertion. A controlled six-pair pilot established useful gains from joint-angle SLSQP for small polygon instances; subsequent rounds may adopt it explicitly. Alternating triangular tilings provide additional structural starts, with both successful and unsuccessful short tests retained. Search success remains numerical until an independent exact Fraction checker verifies every pair, object size and containment inequality. Canonical instance binding is required. Unsupported exact algebraic geometry cannot receive an A or C label. Rational rotations preserve polygon dimensions exactly.

Promotion uses record distance, progress per CPU-second, structural signatures and seed availability, with approximately 10% exploration. Methods far from records or without continued progress are not given unrestricted deep runs. Promotion decisions and operator statistics are retained in `reports/round_*.json`.

## Benchmark provenance and limitations

`catalog/instances.jsonl` stores canonical definitions, normalization, printed precision intervals, proof status and coordinate availability. `catalog/source_snapshots.json` indexes immutable downloaded evidence by SHA-256 and retrieval date. Proved optima and ambiguous definitions are excluded. No missing source coordinates or benchmark digits are invented. All candidate comparisons must beat the entire source precision interval. A public source must be fetched again before any novelty claim.

## Leading numerical results

| Instance | Candidate (approx.) | Published bound (approx.) | Relative gap |\n|---|---:|---:|---:|
'''
    for r in rows[:15]:body+=f"| {r['instance_id']} | {r['objective']:.14g} | {r['benchmark']:.14g} | {r['relative_gap']:.3g} |\n"
    body+='''
## Reproduction

Run `python3 -m packing_engine status` to inspect the ledger, `python3 -m packing_engine campaign` to resume, and `python3 -m unittest discover -s tests -v` to run infrastructure and verifier checks. Create `results/STOP` for a checkpoint-preserving stop; remove it before resuming. Full instructions and methodological caveats are in README.md. No results have been submitted externally.

## Research outcome

Exact bounds and reproducible proof bundles are indexed in [verified_records.md](verified_records.md).

The campaign is incomplete unless the phase above says complete. No new infinite-family theorem or global optimality proof is claimed. Parameterized structural hypotheses require a separate mathematical proof and literature comparison. Negative results, excluded data and unsupported families remain part of the reproducible record.
'''
    (reports/'sprint_summary.md').write_text(body)
    return rows
