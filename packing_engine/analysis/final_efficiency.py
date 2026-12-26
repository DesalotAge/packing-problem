"""Descriptive final performance tables, from saved attempts only."""
from collections import defaultdict
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import sqlite3
import statistics
import time


def resolve_contraction_parent(root, folder):
    """Resolve retained raw output, never the published starting configuration."""
    folder=Path(folder);parent=root/folder/'parent_witness.json'
    pointer=''
    if parent.exists():
        witness=json.loads(parent.read_text())
    else:
        parent=root/folder/'search_experiment.json'
        if not parent.exists():
            return None
        witness=json.loads(parent.read_text()).get('result',{}).get('witness')
        if witness is None:return None
        pointer='#/result/witness'
    proof_path=root/folder/'contraction_proof.json'
    proof=json.loads(proof_path.read_text())
    witness_sha=hashlib.sha256(json.dumps(witness,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    if witness_sha!=proof['parent_witness_sha256']:
        raise ValueError('Contraction parent identity mismatch: '+str(folder))
    container=witness['container'];bound=Fraction(container.get('radius',container.get('side')))
    if bound!=Fraction(proof['previous_radius']):
        raise ValueError('Contraction parent objective mismatch: '+str(folder))
    return witness,proof,{'parent_witness':str(parent.relative_to(root))+pointer,
                        'parent_artifact_sha256':hashlib.sha256(parent.read_bytes()).hexdigest(),
                        'parent_witness_sha256':witness_sha,
                        'contraction_proof_sha256':hashlib.sha256(proof_path.read_bytes()).hexdigest()}


def run(root='.'):
    started=time.process_time();root=Path(root)
    catalog={i['id']:i for i in map(json.loads,(root/'catalog/instances.jsonl').read_text().splitlines())}
    novel=json.loads((root/'reports/final_novelty_assessment.json').read_text())['records_by_id']
    db=sqlite3.connect('file:'+str((root/'results/queue.sqlite3').resolve())+'?mode=ro',uri=True)
    bins=defaultdict(list);attempts=[];paired=defaultdict(dict)
    for ident,r,raw,cpu,wall,payload in db.execute("SELECT j.instance_id,j.round,a.result,a.measured_cpu,a.finished-a.started,j.instance_payload FROM jobs j JOIN attempts a ON j.id=a.job_id WHERE j.kind='search' AND j.round IN (1,2) AND a.status='completed'"):
        i=json.loads(payload);v=json.loads(raw);sense=1 if i['objective']=='minimize' else -1
        interval=novel.get(ident,{}).get('comparison_interval') or catalog[ident]['benchmark']['interval']
        ref=float(Fraction(interval['lower' if sense==1 else 'upper']))
        gain=sense*(float(v.get('round_start_objective',v['objective']))-float(v['objective']))
        gap=sense*(float(v['objective'])-ref)/abs(ref)
        item={'instance_id':ident,'round':r,'group':i['group'],'n':i['n'],'method':i.get('search_method','original mixed search'),
              'cpu':cpu,'wall':wall,'gain':gain,'normalized_gain':gain/abs(ref),'relative_gap':gap,'objective':v['objective'],
              'operators':v.get('operators',{})}
        attempts.append(item);paired[ident][r]=item
        band='<50' if i['n']<50 else '50–199' if i['n']<200 else '200–599' if i['n']<600 else '600+'
        bins[(r,i['group'],band)].append(item)
    def aggregate(r,g,items,band=None):
        cpu=sum(x['cpu'] for x in items)
        return {'round':r,'group':g,**({'n_band':band} if band is not None else {}),'attempts':len(items),'cpu_seconds':cpu,
          'positive_search_gain_count':sum(x['gain']>0 for x in items),'gain_over_1e_minus_10_relative_count':sum(x['normalized_gain']>1e-10 for x in items),
          'numerical_candidates_better_than_comparison_count':sum(x['relative_gap']<0 for x in items),
          'median_relative_gap':statistics.median(x['relative_gap'] for x in items),
          'median_nonnegative_normalized_gain':statistics.median(max(0,x['normalized_gain']) for x in items),
          'normalized_gain_sum_per_cpu_hour':sum(max(0,x['normalized_gain']) for x in items)*3600/cpu if cpu else None}
    aggregates=[aggregate(r,g,items,band) for (r,g,band),items in sorted(bins.items())]
    group_items=defaultdict(list)
    for item in attempts:group_items[(item['round'],item['group'])].append(item)
    group_totals=[aggregate(r,g,items) for (r,g),items in sorted(group_items.items())]
    comparisons=[]
    for ident,items in sorted(paired.items()):
        if set(items)!={1,2}:continue
        a,b=items[1],items[2];sense=1 if catalog[ident]['objective']=='minimize' else -1
        comparisons.append({'instance_id':ident,'n':b['n'],'group':b['group'],'round1_objective':a['objective'],'round2_objective':b['objective'],
              'signed_round2_vs_round1_numerical_gain':sense*(float(a['objective'])-float(b['objective'])),
              'round1_current_round_gain':a['gain'],'round2_current_round_gain':b['gain'],'round1_cpu':a['cpu'],'round2_cpu':b['cpu'],
              'round2_method':b['method'],'round1_gain_per_cpu':a['normalized_gain']/a['cpu'],'round2_gain_per_cpu':b['normalized_gain']/b['cpu']})
    operators=defaultdict(lambda:{'attempts':0,'improvements':0,'cpu_seconds':0.,'internal_size_gain':0.})
    for a in attempts:
        for name,s in a['operators'].items():
            t=operators[(a['round'],a['group'],name)]
            for k in ('attempts','improvements','cpu_seconds'):t[k]+=s.get(k,0)
            t['internal_size_gain']+=s.get('size_gain',0)
    result={'groups':group_totals,'groups_by_count':aggregates,'same_instance_round_comparisons':comparisons,
            'operators':[{'round':r,'group':g,'operator':n,**d} for (r,g,n),d in sorted(operators.items())],
            'paired_instances':len(comparisons),'r2_numerically_better_than_r1':sum(x['signed_round2_vs_round1_numerical_gain']>0 for x in comparisons),
            'r2_not_better_than_r1':sum(x['signed_round2_vs_round1_numerical_gain']<=0 for x in comparisons),
            'r2_lower_gain_rate':sum(x['round2_gain_per_cpu']<x['round1_gain_per_cpu'] for x in comparisons),
            'cpu_seconds':time.process_time()-started,
            'caveats':['Numerical gains are not independent geometric or novelty proofs.','Round2 selection, longer budgets, stronger starts and method changes confound causal comparisons.',
                       'Stored current-round gains exclude previously certified starts; R1-to-R2 endpoint improvement may include those starts.',
                       'Operator internal_size_gain uses solver units, including square half-side and variable-radius objective differences; do not sum it across groups.',
                       'The 1e-10 relative threshold is descriptive sensitivity analysis, not a proof or meaningful-significance standard.']}
    inventory=json.loads((root/'reports/final_certificate_inventory.json').read_text())
    precision=[];omitted=[];outside_contraction_scope=[]
    for h in inventory['historical_round1_records']:
        ident=h['canonical_id']
        if not (root/h['folder']/'contraction_proof.json').exists():
            outside_contraction_scope.append({'instance_id':ident,'folder':h['folder'],
                'reason':'Historical record dossier has no contraction_proof.json; excluded from contraction decomposition, not treated as a missing contraction parent.'})
            continue
        resolved=resolve_contraction_parent(root,h['folder'])
        if resolved is None:
            omitted.append({'instance_id':ident,'folder':h['folder'],'reason':'No retained parent_witness.json or search_experiment.json#/result/witness'})
            continue
        witness,proof,provenance=resolved;container=witness['container']
        raw_bound=Fraction(container.get('radius',container.get('side')));bound=Fraction(h['exact_objective'])
        if Fraction(proof['new_radius'])!=bound or Fraction(proof['radius_reduction'])!=raw_bound-bound:
            raise ValueError('Contraction objective identity mismatch: '+ident)
        interval=novel[ident]['comparison_interval'];ref=Fraction(interval['lower'])
        precision.append({'instance_id':ident,**provenance,'raw_certified_bound_exact':str(raw_bound),
                          'historical_contracted_bound_exact':str(bound),'contraction_gain_exact':str(raw_bound-bound),
                          'raw_parent_beats_final_reference':raw_bound<ref,'contraction_beats_final_reference':bound<ref,
                          'fraction_of_historical_record_gap_from_contraction':float((raw_bound-bound)/(ref-bound)) if ref>bound else None})
    result['historical_contraction_contributions']=precision
    result['historical_contraction_omissions']=omitted
    result['historical_records_outside_contraction_scope']=outside_contraction_scope
    result['historical_raw_parents_already_better_than_reference']=sum(x['raw_parent_beats_final_reference'] for x in precision)
    result['cpu_seconds']=time.process_time()-started
    history=root/'reports/history';history.mkdir(exist_ok=True)
    for suffix in ('json','md'):
        old=root/f'reports/final_efficiency.{suffix}'
        if old.exists():
            data=old.read_bytes();archive=history/f'final_efficiency-{hashlib.sha256(data).hexdigest()}.{suffix}'
            if archive.exists():assert archive.read_bytes()==data
            else:archive.write_bytes(data)
    (root/'reports/final_efficiency.json').write_text(json.dumps(result,indent=2)+'\n')
    body='# Measured search efficiency\n\n'
    body+=f"{len(comparisons)} same-instance Round1–Round2 comparisons; {result['r2_numerically_better_than_r1']} improved numerical endpoints; {result['r2_lower_gain_rate']} had lower normalized current-round gain per CPU second. These counts are not record counts.\n\n"
    body+='\n'.join('- '+x for x in result['caveats'])+'\n\n'
    body+='Group totals pool all object counts within each round; these are observational summaries, not controlled method comparisons.\n\n'
    body+='| Round | Group | Jobs | CPU h | Positive gains | Relative gain >1e-10 | Numerical values better than reference | Median relative gap |\n|---:|---|---:|---:|---:|---:|---:|---:|\n'
    for x in group_totals:
        body+=f"| {x['round']} | {x['group']} | {x['attempts']} | {x['cpu_seconds']/3600:.6f} | {x['positive_search_gain_count']} | {x['gain_over_1e_minus_10_relative_count']} | {x['numerical_candidates_better_than_comparison_count']} | {x['median_relative_gap']:.6g} |\n"
    body+='\nThe count-band table partitions those same jobs; its values are not additional work.\n\n'
    body+='| Round | Group | N band | Jobs | CPU h | Positive gains | Relative gain >1e-10 | Numerical values better than reference | Median relative gap |\n|---:|---|---|---:|---:|---:|---:|---:|---:|\n'
    for x in aggregates:
        body+=f"| {x['round']} | {x['group']} | {x['n_band']} | {x['attempts']} | {x['cpu_seconds']/3600:.6f} | {x['positive_search_gain_count']} | {x['gain_over_1e_minus_10_relative_count']} | {x['numerical_candidates_better_than_comparison_count']} | {x['median_relative_gap']:.6g} |\n"
    body+='\nExact per-instance endpoints, per-CPU rates and operator counters are in [the JSON](final_efficiency.json). Controlled comparisons, including failed methods, remain in [the method log](../METHODS_AND_EXPERIMENTS.md).\n'
    body+=f"\nOf {len(precision)} preserved historical circle-contraction dossiers, {result['historical_raw_parents_already_better_than_reference']} raw parent bounds already beat the final audited reference. Exact per-instance contraction gains and their fractions of the historical public-bound gap are in the JSON. This decomposes a bound change; it does not prove that the underlying contact topology changed.\n"
    body+=f"\nEvery included parent is hash-bound to its retained contraction proof, with exact previous/new radius and reduction identities checked. For cci-639 the raw parent is the witness embedded in `search_experiment.json#/result/witness`, not the published `starting_configuration.json`. Missing contraction parents: {len(omitted)}. A further {len(outside_contraction_scope)} historical record dossiers have no contraction proof and lie outside this decomposition. Reasons are explicit in the JSON. Previous versions of these descriptive reports are preserved by content hash in `reports/history/`.\n"
    (root/'reports/final_efficiency.md').write_text(body)
    print(json.dumps({k:result[k] for k in ('paired_instances','r2_numerically_better_than_r1','r2_lower_gain_rate','cpu_seconds')}));return result


if __name__=='__main__':run()
