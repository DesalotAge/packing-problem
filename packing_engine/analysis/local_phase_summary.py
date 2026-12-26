"""Export isolated local-phase analysis outputs; no DB, optimizer or verifier.

python -m packing_engine.analysis.local_phase_summary [STAGE ...]
With no stage arguments, use every current local-phase-analysis report.
"""
from __future__ import annotations
import argparse
from collections import Counter, defaultdict
import csv
from datetime import datetime, timezone
from fractions import Fraction as F
import hashlib
import io
import json
from pathlib import Path
import time

ROOT = Path(__file__).resolve().parents[2]
REPORTS = ROOT / 'reports/local_solver_phase'
RESULTS = ROOT / 'results/local_solver_phase'
THRESHOLD = F(1, 10**10)


def sha_bytes(raw):return hashlib.sha256(raw).hexdigest()


def exact_stats(values):
    values = sorted(F(x) for x in values)
    if not values:return {'count': 0, 'best_exact': None, 'median_exact': None, 'mean_exact': None}
    n = len(values)
    median = values[n//2] if n % 2 else (values[n//2-1]+values[n//2])/2
    return {'count': n, 'best_exact': str(values[0]), 'median_exact': str(median),
            'mean_exact': str(sum(values, F())/n)}


def numeric_stats(values):
    values = sorted(x for x in values if x is not None)
    if not values:return {'count': 0}
    n = len(values)
    return {'count': n, 'min': values[0], 'median': values[n//2] if n % 2 else sum(values[n//2-1:n//2+1])/2,
            'mean': sum(values)/n, 'max': values[-1]}


def unique_costs(rows):
    jobs = {}
    for row in rows:
        for job in row.get('certificate_jobs', []):
            if job['job_id'] in jobs and jobs[job['job_id']] != job:
                raise ValueError('Inconsistent shared proof cost')
            jobs[job['job_id']] = job
    return {'job_count': len(jobs), 'measured_cpu': sum(j['measured_cpu'] for j in jobs.values()),
            'charged_cpu': sum(j['charged_cpu'] for j in jobs.values()),
            'failed_attempts': sum(a['status'] not in ('completed', 'running') for j in jobs.values() for a in j['attempts'])}


def primary_target(row):
    return next((t for t in row.get('target_times', []) if t['target_label'] == 'primary_relative_1e-10'), {})


def flatten(stage, row, report_path, report_sha):
    certified = row.get('certified_comparison') or {}
    numeric = row.get('numerical_comparison') or {}
    source, start = F(row['source_radius_exact']), F(row['converted_radius_exact'])
    final = F(certified['final_exact']) if certified else None
    retained = min(source, start, final) if final is not None else min(source, start)
    primary = primary_target(row)
    costs = unique_costs([row])
    return {'stage': stage, 'case_id': row['case_id'], 'n': int(row['case_id'].split('-')[-1]),
            'arm': row['arm'], 'replica': row['replica'], 'seed': row['seed'],
            'job_id': row['job_id'], 'status': row['status'], 'attempt_count': row['attempt_count'],
            'allocation_cpu': row['allocation_cpu'], 'source_exact': str(source), 'converted_start_exact': str(start),
            'raw_candidate_exact': numeric.get('final_exact'), 'certified_final_exact': str(final) if final is not None else None,
            'raw_certified_gain_vs_source_exact': certified.get('gain_vs_source_exact'),
            'genuine_certified_gain': certified.get('strict_gain'), 'meaningful_certified_gain': certified.get('meaningful_gain'),
            'relative_certified_gain_exact': certified.get('relative_gain_exact'),
            'conversion_recovery_only': certified.get('recovery_only'),
            'candidate_regression_vs_source': certified.get('regression_vs_source'),
            'retained_portfolio_bound_exact': str(retained),
            'retained_portfolio_gain_vs_source_exact': str(source-retained),
            'retained_portfolio_relative_gain_exact': str((source-retained)/source),
            'actual_start_binding_valid': row['actual_start_binding_valid'], 'endpoint_status': row['endpoint_status'],
            'witness_sha256': row.get('witness_sha256'),
            'endpoint_certificate_path': row.get('certificate_reference', {}).get('path'),
            'endpoint_certificate_sha256': row.get('certificate_reference', {}).get('sha256'),
            'primary_target_exact': primary.get('target_exact'), 'primary_target_status': primary.get('status'),
            'primary_target_right_censored': primary.get('right_censored'),
            'primary_hit_process_cpu': primary.get('first_hit_process_cpu_seconds'),
            'primary_hit_invocation_cpu': primary.get('first_hit_invocation_cpu_seconds'),
            'primary_observation_cpu': primary.get('observation_cpu_seconds'),
            'primary_clock_scope': primary.get('observation_cpu_scope'),
            'primary_proof_path': primary.get('certificate_reference', {}).get('path'),
            'primary_proof_sha256': primary.get('certificate_reference', {}).get('sha256'),
            'primary_proof_measured_cpu': primary.get('proof_cpu_measured', 0),
            'primary_proof_charged_cpu': primary.get('proof_cpu_charged', 0),
            'search_cpu': row['search_cpu'], 'measured_search_process_cpu': row['measured_process_cpu'],
            'charged_search_cpu': row['charged_cpu'], 'certificate_measured_cpu': costs['measured_cpu'],
            'certificate_charged_cpu': costs['charged_cpu'], 'certificate_job_count': costs['job_count'],
            'certificate_failed_attempts': costs['failed_attempts'],
            'certificate_job_ids': sorted({j['job_id'] for j in row.get('certificate_jobs', [])}),
            'verification_requests': row.get('verification_requests', []),
            'analysis_path': report_path, 'analysis_sha256': report_sha}


def aggregate_case(rows, original_rows):
    certified = [r for r in rows if r['certified_final_exact'] is not None]
    hits = [r for r in rows if r['primary_target_status'] == 'independently_certified_hit']
    return {'planned': len(rows), 'certified_endpoints': len(certified),
            'status_counts': dict(Counter(r['status'] for r in rows)),
            'raw_certified_radius': exact_stats([r['certified_final_exact'] for r in certified]),
            'retained_portfolio_radius_all_planned': exact_stats([r['retained_portfolio_bound_exact'] for r in rows]),
            'strict_gain_count': sum(r['genuine_certified_gain'] is True for r in rows),
            'meaningful_gain_count': sum(r['meaningful_certified_gain'] is True for r in rows),
            'strict_gain_frequency_all_planned_exact': str(F(sum(r['genuine_certified_gain'] is True for r in rows), len(rows))),
            'meaningful_gain_frequency_all_planned_exact': str(F(sum(r['meaningful_certified_gain'] is True for r in rows), len(rows))),
            'planned_search_cpu': sum(r['allocation_cpu'] for r in rows),
            'charged_search_cpu': sum(r['charged_search_cpu'] for r in rows),
            'measured_search_process_cpu': sum(r['measured_search_process_cpu'] for r in rows),
            'certificate_costs': unique_costs(original_rows),
            'primary_target_status_counts_all_planned': dict(Counter(r['primary_target_status'] for r in rows)),
            'primary_target_success_count': len(hits),
            'primary_target_success_frequency_all_planned_exact': str(F(len(hits),len(rows))),
            'certified_primary_hit_process_cpu_successes_only': numeric_stats([r['primary_hit_process_cpu'] for r in hits]),
            'certified_primary_hit_invocation_cpu_successes_only': numeric_stats([r['primary_hit_invocation_cpu'] for r in hits]),
            'time_statistics_caveat': 'Conditional on proved hits; success counts/censoring include all planned runs. No survival mean is inferred from successful survivors.'}


def build(stages=None):
    begun = time.process_time();inputs=[];trials=[];stage_data={}
    paths = [REPORTS/(s+'.json') for s in stages] if stages else sorted(REPORTS.glob('*.json'))
    for path in paths:
        raw = path.read_bytes();report = json.loads(raw)
        if not str(report.get('version','')).startswith('local-phase-analysis-'):continue
        if report['version'] == 'local-phase-analysis-v1':
            raise ValueError('Regenerate old stage analysis before exporting: '+str(path))
        stage=report['stage'];relative=str(path.relative_to(ROOT));digest=sha_bytes(raw)
        inputs.append({'path':relative,'sha256':digest,'generated_at':report['generated_at']})
        rows=[flatten(stage,r,relative,digest) for r in report['rows']];trials.extend(rows)
        cases={}
        for case in sorted({r['case_id'] for r in rows},key=lambda x:int(x.split('-')[-1])):
            arms={}
            for arm in report['arms']:
                selected=[r for r in rows if r['case_id']==case and r['arm']==arm]
                original=[r for r in report['rows'] if r['case_id']==case and r['arm']==arm]
                arms[arm]=aggregate_case(selected,original)
            planned={v['planned_search_cpu'] for v in arms.values()};charged={v['charged_search_cpu'] for v in arms.values()}
            cases[case]={'arms':arms,'equal_aggregate_planned_search_cpu':len(planned)==1,
                         'equal_aggregate_charged_search_cpu':len(charged)==1,
                         'all_endpoints_certified':all(v['certified_endpoints']==v['planned'] for v in arms.values()),
                         'quality_comparison_scope':'Within this case and stage only; equal hard search allocation. Certification CPU is reported separately and can differ.'}
        pairs={}
        for p in report['paired']:
            key=p['left']+' versus '+p['right'];pairs.setdefault(key,{'strict':Counter(),'meaningful':Counter(),'numerical_only':Counter(),'primary_target_times':Counter(),'cases':defaultdict(list)})
            rec=pairs[key];rec['strict'][p['strict']]+=1;rec['meaningful'][p['meaningful']]+=1;rec['numerical_only'][p['numerical_strict']]+=1
            rec['cases'][p['case_id']].append(p)
            for t in p.get('targets',[]):
                if t['target_label']=='primary_relative_1e-10':rec['primary_target_times'][t['time_outcome']]+=1
        stage_data[stage]={'analysis_input':inputs[-1],'cases':cases,'paired_outcomes':pairs,
                           'arm_counts_and_cpu':report['arms'],'failures':report['failures'],'metadata_issues':report['issues'],
                           'pooled_radius_statistics':None,'no_pooling_reason':'Different n have different radius scales and source quality; no across-n mean/best radius is computed.'}
    if not inputs:raise ValueError('No stage analysis outputs available')
    return {'version':'local-phase-summary-v1','generated_at':datetime.now(timezone.utc).isoformat(),
            'inputs':inputs,'stages':stage_data,'trials':trials,'adoption_decision':None,
            'geometry_or_optimization_performed':False,'database_accessed':False,
            'meaningful_relative_threshold_exact':str(THRESHOLD),
            'portfolio_policy':'min(exact source, certified converted start, certified final if available). A failed or pending candidate leaves the prior portfolio intact. Raw candidate regression is distinct from retained algorithm output.',
            'measurement_policy':'Same aggregate hard SEARCH CPU is checked per stage/case. Actual CPU and charged proof CPU are separate, not forced equal. Pending/unproved endpoints remain missing rather than fabricated as valid.',
            'censoring_policy':'Primary target is source*(1-1e-10). Pending proofs are not right-censors. Missing process clocks remain unknown; invocation-only clocks are not upgraded. Shared proof job IDs are counted once, not once per alias.',
            'analysis_cpu_seconds':time.process_time()-begun}


def markdown(data):
    lines=['# Local-solver comparison summary','','No adoption decision is made here. Results use saved stage analyses only; no geometry checks, optimization, queue changes or source searches were performed.','',data['portfolio_policy'],'',data['measurement_policy'],'',data['censoring_policy'],'']
    for stage,report in data['stages'].items():
        lines += [f'## {stage}','','Statistics remain separate for each circle count. Exact rational values are preserved in JSON and CSV. The raw certified-radius summaries exclude unproved endpoints; the retained portfolio includes all planned trials.','',
                  '| Case | Arm | Certified/planned | Best certified R | Median certified R | Mean certified R | Best retained R | Strict/meaningful gains | Search allocation CPU | Charged proof CPU |',
                  '|---|---|---:|---:|---:|---:|---:|---:|---:|---:|']
        for case,c in report['cases'].items():
            for arm,a in c['arms'].items():
                fmt=lambda v:format(float(F(v)),'.15g') if v is not None else 'pending'
                s=a['raw_certified_radius'];p=a['retained_portfolio_radius_all_planned']
                lines.append(f'| {case} | {arm} | {a["certified_endpoints"]}/{a["planned"]} | {fmt(s["best_exact"])} | {fmt(s["median_exact"])} | {fmt(s["mean_exact"])} | {fmt(p["best_exact"])} | {a["strict_gain_count"]}/{a["meaningful_gain_count"]} | {a["planned_search_cpu"]:g} | {a["certificate_costs"]["charged_cpu"]:g} |')
        lines+=['','Paired results retain unresolved and negative outcomes:','']
        for name,p in report['paired_outcomes'].items():
            lines.append(f'- {name}: strict {dict(p["strict"])}; meaningful {dict(p["meaningful"])}; primary-target time outcomes {dict(p["primary_target_times"])}.')
        lines+=['','Primary target success frequencies use all planned trials:','']
        for case,c in report['cases'].items():
            for arm,a in c['arms'].items():
                lines.append(f'- {case}, {arm}: {a["primary_target_success_count"]}/{a["planned"]}; {a["primary_target_status_counts_all_planned"]}.')
        lines+=['',f'Preserved failed/abandoned search attempts: {len(report["failures"])}. Metadata issues: {len(report["metadata_issues"])}. No radius quality is pooled across different n.','']
    lines += [f'Export analysis CPU: {data["analysis_cpu_seconds"]:.6f}s.']
    return '\n'.join(lines)+'\n'


def preserve_and_write(path, raw):
    if path.exists():
        previous=path.read_bytes();archive=REPORTS/'history'/'summary_exports'/(sha_bytes(previous)+'-'+path.name)
        archive.parent.mkdir(parents=True,exist_ok=True)
        if not archive.exists():archive.write_bytes(previous)
    path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(raw)


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('stages',nargs='*');a=p.parse_args()
    data=build(a.stages or None);buffer=io.StringIO();writer=csv.DictWriter(buffer,fieldnames=list(data['trials'][0]));writer.writeheader()
    for row in data['trials']:
        writer.writerow({k:json.dumps(v,sort_keys=True) if isinstance(v,(dict,list)) else v for k,v in row.items()})
    preserve_and_write(RESULTS/'RESULTS.csv',buffer.getvalue().encode())
    preserve_and_write(REPORTS/'comparison_summary.json',(json.dumps(data,indent=2)+'\n').encode())
    preserve_and_write(REPORTS/'comparison_summary.md',markdown(data).encode())
    print(json.dumps({'stages':list(data['stages']),'trials':len(data['trials']),'analysis_cpu_seconds':data['analysis_cpu_seconds']}))


if __name__=='__main__':main()
