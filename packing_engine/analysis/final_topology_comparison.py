"""Cheap final same-instance graph analysis; reuse the frozen Round1 archive."""
import json
import os
from pathlib import Path
import sqlite3
import time
for name in ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','NUMEXPR_NUM_THREADS'):
    os.environ[name]='1'
from ..topology_diagnostics_v1 import contact_graph,digest


def run(root='.',cpu_limit=12):
    root=Path(root);started=time.process_time()
    previous=json.loads((root/'results/topology_v1/round_1/summary.json').read_text())
    old={r['instance_id']:r for r in previous['records']}
    output=root/'results/final_topology_round2';output.mkdir(exist_ok=True)
    db=sqlite3.connect('file:'+str((root/'results/queue.sqlite3').resolve())+'?mode=ro',uri=True)
    rows=[];errors=[];tolerances=previous['tolerances']
    for ident,job,raw in db.execute("SELECT j.instance_id,j.id,a.result FROM jobs j JOIN attempts a ON j.id=a.job_id WHERE j.kind='search' AND j.round=2 AND a.status='completed' ORDER BY j.instance_id"):
        if time.process_time()-started>cpu_limit:
            errors.append({'instance_id':ident,'error':'analysis CPU cap reached'});break
        result=json.loads(raw);witness=result['witness'];sha=digest(witness);path=output/(job+'.json')
        if path.exists():
            record=json.loads(path.read_text())
            if record['witness_sha256']!=sha:raise ValueError('Immutable topology artifact witness mismatch')
        else:
            graphs=[contact_graph(witness,t) for t in tolerances]
            record={'instance_id':ident,'job_id':job,'round':2,'witness_sha256':sha,'graphs':graphs}
            path.write_text(json.dumps(record,separators=(',',':'))+'\n')
        before=old[ident];graphs=record['graphs']
        changed=[g['signature']['wl_hash']!=before['signatures'][j] for j,g in enumerate(graphs)]
        rows.append({'instance_id':ident,'n':witness['n'],'family':witness['family'],
                     'round1_graph_path':before['path'],'round2_graph_path':str(path),
                     'changed_wl_at_tolerances':changed,'round1_object_edges':before['object_edges'],
                     'round2_object_edges':[g['object_edge_count'] for g in graphs],
                     'round1_boundary_contacts':before['boundary_contacts'],
                     'round2_boundary_contacts':[g['boundary_contact_count'] for g in graphs],
                     'round2_violation_diagnostics':[[g['deep_overlap_pairs'],g['deep_boundary_violations']] for g in graphs],
                     'round1_witness_sha256':before['witness_sha256'],'round2_witness_sha256':sha})
    counts={'comparisons':len(rows),'changed_both_thresholds':sum(all(r['changed_wl_at_tolerances']) for r in rows),
            'unchanged_both_thresholds':sum(not any(r['changed_wl_at_tolerances']) for r in rows),
            'threshold_dependent_change':sum(any(r['changed_wl_at_tolerances']) and not all(r['changed_wl_at_tolerances']) for r in rows)}
    report={'tolerances':tolerances,'counts':counts,'comparisons':rows,'errors':errors,'cpu_seconds':time.process_time()-started,
            'limitations':['Numerical proximity graphs, not exact contact proofs.','Different WL invariants show different threshold graphs, not necessarily new packing topology: closing small gaps can change edges.',
                           'Equal WL invariants do not prove graph isomorphism.','No original published-source graph alignment or defect-topology novelty is asserted.','Round1 graphs were reused without recomputation.']}
    (root/'reports/final_topology_comparison.json').write_text(json.dumps(report,indent=2)+'\n')
    body='# Same-instance Round1–Round2 contact diagnostics\n\n'+str(counts)+'\n\n'
    body+='\n'.join('- '+x for x in report['limitations'])+'\n\n| Instance | Changed at 1e-6 | Changed at 1e-4 | R1 object edges | R2 object edges |\n|---|---|---|---|---|\n'
    body+=''.join(f"| {r['instance_id']} | {r['changed_wl_at_tolerances'][0]} | {r['changed_wl_at_tolerances'][1]} | {r['round1_object_edges']} | {r['round2_object_edges']} |\n" for r in rows)
    (root/'reports/final_topology_comparison.md').write_text(body)
    print(json.dumps({'counts':counts,'errors':errors,'cpu_seconds':report['cpu_seconds']}));return report


if __name__=='__main__':run()
