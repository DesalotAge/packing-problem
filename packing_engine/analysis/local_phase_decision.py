"""Read-only practical-criteria summary from saved local phase analysis JSON.

python -m packing_engine.analysis.local_phase_decision --stage confirm_v1
Optional: --reliability-stage reliability_v1 --reliability-control original_baseline
Incomplete stages require --allow-interim. No adoption decision is made here.
"""
from __future__ import annotations
import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
from fractions import Fraction as F
import hashlib
import json
from pathlib import Path
import time

ROOT=Path(__file__).resolve().parents[2]
REPORTS=ROOT/'reports/local_solver_phase'
PRACTICAL=F(1,10**10)
ESCAPE=F(1,10**5)


def exact_stats(values):
    values=sorted(F(v) for v in values);n=len(values)
    if not n:return {'count':0}
    return {'count':n,'best_exact':str(values[0]),'worst_exact':str(values[-1]),
            'median_exact':str(values[n//2] if n%2 else (values[n//2-1]+values[n//2])/2),
            'mean_exact':str(sum(values,F())/n),'range_width_exact':str(values[-1]-values[0])}


def read_stage(stage):
    if Path(stage).name!=stage:raise ValueError('Simple stage name required')
    path=REPORTS/(stage+'.json');raw=path.read_bytes();data=json.loads(raw)
    if not str(data.get('version','')).startswith('local-phase-analysis-'):raise ValueError('Not a stage analysis')
    return data,{'path':str(path.relative_to(ROOT)),'sha256':hashlib.sha256(raw).hexdigest(),
                 'generated_at':data['generated_at']}


def certified(row):return row.get('certified_comparison')


def primary(row):
    return next((t for t in row.get('target_times',[]) if t['target_label']=='primary_relative_1e-10'),{})


def bound(row):return F(certified(row)['final_exact'])


def percent_reduction(control,candidate):
    if control is None or candidate is None or control<=0:return None
    # Exact arithmetic on the recorded decimal CPU values, not exact physical timing.
    return str(100*(F(str(control))-F(str(candidate)))/F(str(control)))


def summarize(data,control,candidate,reliability=False):
    rows=[r for r in data['rows'] if r['arm'] in (control,candidate)]
    if not rows or {r['arm'] for r in rows}!={control,candidate}:raise ValueError('Both requested arms required')
    cases=sorted({r['case_id'] for r in rows},key=lambda x:int(x.split('-')[-1]))
    if reliability and cases!=['cci-1145']:raise ValueError('Reliability stage must contain only cci-1145')
    paired=[];per_case={};source_gain_counts=[];systematic=[];target_frequencies={}
    for case in cases:
        group=[r for r in rows if r['case_id']==case];arms={}
        for arm in (control,candidate):
            rr=[r for r in group if r['arm']==arm];good=[r for r in rr if certified(r)]
            hits=[r for r in rr if primary(r).get('status')=='independently_certified_hit']
            genuine=sum(certified(r)['strict_gain'] for r in good)
            arms[arm]={'planned':len(rr),'certified':len(good),'endpoint_radii':exact_stats([bound(r) for r in good]),
                       'genuine_source_and_start_gain_count':genuine,
                       'genuine_gain_frequency_all_planned_exact':str(F(genuine,len(rr))),
                       'meaningful_gain_count':sum(certified(r)['meaningful_gain'] for r in good),
                       'primary_target_certified_hit_count':len(hits),
                       'primary_target_status_counts':dict(Counter(primary(r).get('status','missing') for r in rr)),
                       'primary_target_right_censored_count':sum(primary(r).get('right_censored') is True for r in rr),
                       'primary_target_pending_proof_count':sum(primary(r).get('status')=='numerical_hit_pending_proof' for r in rr),
                       'planned_search_cpu':sum(r['allocation_cpu'] for r in rr),
                       'measured_search_process_cpu':sum(r['measured_process_cpu'] for r in rr),
                       'charged_search_cpu':sum(r['charged_cpu'] for r in rr)}
            if reliability:
                escapes=[r for r in good if bound(r)<=F(r['source_radius_exact'])*(1-ESCAPE)]
                arms[arm].update(escape_relative_target_exact=str(ESCAPE),escape_count=len(escapes),
                                 escape_frequency_all_planned_exact=str(F(len(escapes),len(rr))))
        if arms[candidate]['genuine_source_and_start_gain_count']>0:source_gain_counts.append(case)
        target_frequencies[case]={arm:str(F(arms[arm]['primary_target_certified_hit_count'],arms[arm]['planned'])) for arm in arms}
        casepairs=[]
        for replica in sorted({r['replica'] for r in group}):
            control_rows=[r for r in group if r['arm']==control and r['replica']==replica]
            candidate_rows=[r for r in group if r['arm']==candidate and r['replica']==replica]
            if len(control_rows)!=1 or len(candidate_rows)!=1:raise ValueError('Missing/duplicate paired row')
            a,b=control_rows[0],candidate_rows[0]
            compatible=(a['seed']==b['seed'] and a['allocation_cpu']==b['allocation_cpu'] and
                        F(a['source_radius_exact'])==F(b['source_radius_exact']) and
                        F(a['converted_radius_exact'])==F(b['converted_radius_exact']))
            p={'case_id':case,'replica':replica,'paired_design_valid':compatible,
               'strict':'unresolved','meaningful':'unresolved','primary_target_pair':'unresolved',
               'process_cpu_percent_reduction':None,'process_plus_proof_cpu_percent_reduction':None,
               'invocation_only_percent_reduction':None}
            if compatible and certified(a) and certified(b):
                diff=bound(a)-bound(b);scale=min(F(a['source_radius_exact']),F(a['converted_radius_exact']))
                p.update(strict='candidate_win' if diff>0 else 'candidate_loss' if diff<0 else 'tie',
                         meaningful=('candidate_win' if diff>0 else 'candidate_loss') if abs(diff)/scale>=PRACTICAL else 'within_threshold',
                         relative_difference_exact=str(diff/scale))
                if reliability:
                    target=F(a['source_radius_exact'])*(1-ESCAPE);ca=bound(a)<=target;cb=bound(b)<=target
                    p['escape_discordance']='both_escape' if ca and cb else 'candidate_only' if cb else 'control_only' if ca else 'neither_escape'
            ta,tb=primary(a),primary(b);hit='independently_certified_hit'
            if compatible and ta.get('status')==tb.get('status')==hit:
                p['primary_target_pair']='both_certified_hits'
                ap,bp=ta.get('first_hit_process_cpu_seconds'),tb.get('first_hit_process_cpu_seconds')
                p['process_cpu_percent_reduction']=percent_reduction(ap,bp)
                if ap is not None and bp is not None:
                    p['process_plus_proof_cpu_percent_reduction']=percent_reduction(ap+ta['proof_cpu_measured'],bp+tb['proof_cpu_measured'])
                else:
                    p['invocation_only_percent_reduction']=percent_reduction(ta.get('first_hit_invocation_cpu_seconds'),tb.get('first_hit_invocation_cpu_seconds'))
                p.update(control_proof_cpu=ta.get('proof_cpu_measured'),candidate_proof_cpu=tb.get('proof_cpu_measured'),
                         control_process_cpu=ap,candidate_process_cpu=bp)
            elif ta.get('right_censored') is True and tb.get('right_censored') is True:p['primary_target_pair']='both_right_censored'
            elif ta.get('status')==hit and tb.get('right_censored') is True:p['primary_target_pair']='control_hit_candidate_censored'
            elif tb.get('status')==hit and ta.get('right_censored') is True:p['primary_target_pair']='candidate_hit_control_censored'
            casepairs.append(p);paired.append(p)
        losses=sum(p['meaningful']=='candidate_loss' for p in casepairs)
        # Literal protocol condition: at least three of four confirmation replicas.
        if not reliability and losses>=3:systematic.append(case)
        per_case[case]={'arms':arms,'strict_pairs':dict(Counter(p['strict'] for p in casepairs)),
                        'meaningful_pairs':dict(Counter(p['meaningful'] for p in casepairs)),
                        'primary_target_pairs':dict(Counter(p['primary_target_pair'] for p in casepairs)),
                        'equal_aggregate_search_allocation':arms[control]['planned_search_cpu']==arms[candidate]['planned_search_cpu']}
        if reliability:per_case[case]['escape_discordance']=dict(Counter(p.get('escape_discordance','unresolved') for p in casepairs))
    strict=Counter(p['strict'] for p in paired);meaningful=Counter(p['meaningful'] for p in paired)
    full=all(r['status']=='completed' and certified(r) and r['actual_start_binding_valid'] for r in rows)
    target_pending=any(primary(r).get('status') in ('numerical_hit_pending_proof','run_incomplete','missing') for r in rows)
    process_stats=exact_stats([p['process_cpu_percent_reduction'] for p in paired if p['process_cpu_percent_reduction'] is not None])
    inclusive_stats=exact_stats([p['process_plus_proof_cpu_percent_reduction'] for p in paired if p['process_plus_proof_cpu_percent_reduction'] is not None])
    report={'stage':data['stage'],'scope':'separate_1145_reliability' if reliability else 'heldout_confirmation',
            'control':control,'candidate':candidate,'all_endpoints_complete_and_certified':full,
            'primary_target_proofs_pending':target_pending,'per_n':per_case,'paired':paired,
            'strict_outcomes':dict(strict),'meaningful_outcomes':dict(meaningful),
            'process_cpu_percent_reduction_both_hit':process_stats,
            'process_plus_proof_cpu_percent_reduction_both_hit':inclusive_stats,
            'paired_reduction_counts':{'both_hit_process_clock':process_stats['count'],'total_pairs':len(paired)},
            'primary_target_pair_counts':dict(Counter(p['primary_target_pair'] for p in paired)),
            'no_pooled_radius_quality_across_n':True,'adoption_decision':None}
    if reliability:
        report['escape_discordance']=dict(Counter(p.get('escape_discordance','unresolved') for p in paired))
        report['interpretation']='New paired endpoint escape frequency at relative1e-5, using existing proofs only. Separate from held-out confirmation; no threshold/adoption criterion is retroactively changed.'
        return report
    expected_cases={'cci-724','cci-825','cci-926','cci-1010','cci-1398','cci-1482'}
    design_valid=(set(cases)==expected_cases and all(p['paired_design_valid'] for p in paired)
                  and all(a['planned']>=4 for c in per_case.values() for a in c['arms'].values())
                  and not data.get('issues'))
    nontrivial=meaningful['candidate_win']+meaningful['candidate_loss']
    win_share=F(meaningful['candidate_win'],nontrivial) if nontrivial else None
    no_lower=all(F(v[candidate])>=F(v[control]) for v in target_frequencies.values())
    endpoint_criteria={'genuine_gains_at_least_three_counts':len(source_gain_counts)>=3,
                       'source_gain_counts':source_gain_counts,
                       'two_thirds_of_nontrivial_pairs':win_share is not None and win_share>=F(2,3),
                       'nontrivial_definition':'Absolute paired radius difference / min(source,start) >=1e-10.',
                       'nontrivial_pairs':nontrivial,'candidate_win_share_exact':str(win_share) if win_share is not None else None,
                       'no_systematic_meaningful_regression':not systematic,'systematic_regression_counts':systematic}
    quality=endpoint_criteria['genuine_gains_at_least_three_counts'] and endpoint_criteria['two_thirds_of_nontrivial_pairs'] and not systematic
    timepass=process_stats['count']>0 and F(process_stats['median_exact'])>=20 and no_lower and not systematic
    report['preregistered_criteria']={'confirmation_design_valid':design_valid,
        'design_requirement':'Six fixed confirmation counts, at least four replicas per arm, matched seeds/starts/allocations, no saved metadata issues.',
        'quality':endpoint_criteria,'quality_criterion_met':quality if full and design_valid else None,
        'time':{'median_paired_process_reduction_at_least_20_percent':process_stats['count']>0 and F(process_stats['median_exact'])>=20,
                'no_lower_target_success_frequency_per_count':no_lower,'target_frequencies_all_planned':target_frequencies,
                'frequency_interpretation':'Conservative per-count interpretation; no pooling away a count-specific frequency loss.',
                'no_systematic_endpoint_regression':not systematic,
                'process_plus_proof_median_at_least_20_percent':inclusive_stats['count']>0 and F(inclusive_stats['median_exact'])>=20},
        'time_criterion_met':timepass if full and design_valid and not target_pending else None,
        'criteria_are_practical_not_statistical_significance':True,
        'caveat':'Paired hit-time reductions condition on both hitting; counts and censored outcomes remain visible. No confidence interval or blanket significance claim is inferred.'}
    return report


def render(data):
    lines=['# Local-solver decision metrics','','This helper reports evidence and practical criteria; it makes no adoption decision. Numerical search and geometric checking were not invoked.','']
    for report in data['stage_reports']:
        lines += [f'## {report["stage"]}: {report["scope"]}','','| Count | Arm | Certified/planned | Best R | Median R | Mean R | Worst R | Range width | Genuine gain frequency | Primary hits |','|---|---|---:|---:|---:|---:|---:|---:|---:|---:|']
        for case,c in report['per_n'].items():
            for arm,a in c['arms'].items():
                stats=a['endpoint_radii'];display=lambda k:format(float(F(stats[k])),'.16g') if k in stats else 'pending'
                lines.append(f'| {case} | {arm} | {a["certified"]}/{a["planned"]} | {display("best_exact")} | {display("median_exact")} | {display("mean_exact")} | {display("worst_exact")} | {display("range_width_exact")} | {a["genuine_source_and_start_gain_count"]}/{a["planned"]} | {a["primary_target_certified_hit_count"]}/{a["planned"]} |')
        lines += ['',f'Strict paired outcomes: {report["strict_outcomes"]}. Meaningful outcomes: {report["meaningful_outcomes"]}.',
                  f'Primary target paired hit/censor outcomes: {report["primary_target_pair_counts"]}.',
                  f'Process-CPU paired percent reductions, both-hit pairs only: {report["process_cpu_percent_reduction_both_hit"]}.',
                  f'Process-plus-proof paired percent reductions: {report["process_plus_proof_cpu_percent_reduction_both_hit"]}.','']
        if 'preregistered_criteria' in report:
            lines += ['Preregistered practical criteria (full details in JSON):','',
                      '```json',json.dumps(report['preregistered_criteria'],indent=2),'```','']
        else:lines += [report['interpretation'],'',f'Endpoint escape discordance: {report["escape_discordance"]}.','']
    lines += ['Exact rational radii and recorded-clock arithmetic are retained in JSON. Timing values remain measurements, not mathematically exact physical CPU times. Negative reductions indicate slower candidate hits. No quality radius is pooled across counts.',f'Helper CPU: {data["analysis_cpu_seconds"]:.6f}s.']
    return '\n'.join(lines)+'\n'


def main():
    started=time.process_time();p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--stage',default='confirm_v1');p.add_argument('--control',default='original_baseline');p.add_argument('--candidate',default='adaptive_trust')
    p.add_argument('--reliability-stage');p.add_argument('--reliability-control',default='original_baseline');p.add_argument('--allow-interim',action='store_true');args=p.parse_args()
    data,ref=read_stage(args.stage);reports=[summarize(data,args.control,args.candidate)];refs=[ref]
    if args.reliability_stage:
        data,ref=read_stage(args.reliability_stage);reports.append(summarize(data,args.reliability_control,args.candidate,True));refs.append(ref)
    if not args.allow_interim and any(not r['all_endpoints_complete_and_certified'] or
            (r['scope']=='heldout_confirmation' and r['primary_target_proofs_pending']) for r in reports):
        raise SystemExit('Stage/proofs incomplete: no output written. Explicit --allow-interim preserves pending status.')
    output={'version':'local-phase-decision-v1','generated_at':datetime.now(timezone.utc).isoformat(),'inputs':refs,
            'stage_reports':reports,'adoption_decision':None,'analysis_cpu_seconds':time.process_time()-started}
    for suffix,raw in [('.json',(json.dumps(output,indent=2)+'\n').encode()),('.md',render(output).encode())]:
        path=REPORTS/('decision_metrics'+suffix)
        if path.exists():
            old=path.read_bytes();history=REPORTS/('decision_metrics.previous-'+hashlib.sha256(old).hexdigest()+suffix)
            if not history.exists():history.write_bytes(old)
        path.write_bytes(raw)
    print(json.dumps({'stages':[r['stage'] for r in reports],'analysis_cpu_seconds':output['analysis_cpu_seconds']}))


if __name__=='__main__':main()
