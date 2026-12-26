"""Descriptive near-contact graph sensitivity; no optimizer or exact checker.

Distances and thresholds here are floating measurements, not geometric proofs.
Circle labels are preserved in each archived source and its numerical successor.
"""
from __future__ import annotations
import os
for _key in ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','NUMEXPR_NUM_THREADS'):
    os.environ[_key]='1'
import hashlib,json,time
from fractions import Fraction as F
from pathlib import Path
import numpy as np
from scipy.spatial import cKDTree

ROOT=Path(__file__).resolve().parents[2]
REPORT=ROOT/'reports/local_solver_phase'
BASE=ROOT/'results/local_solver_phase'

def graph(w,tol):
    points=np.array([[float(F(o['x'])),float(F(o['y']))] for o in w['objects']])
    radius=float(F(w['container']['radius']))
    pairs=set(cKDTree(points).query_pairs(2+tol))
    boundary=set(np.flatnonzero(radius-1-np.linalg.norm(points,axis=1)<=tol).tolist())
    return pairs,boundary

def main():
    begun=time.process_time();records=[];inputs=[]
    for stage in ('tuning_v1','confirm_v1'):
        path=REPORT/(stage+'.json');raw=path.read_bytes();data=json.loads(raw)
        inputs.append({'path':str(path.relative_to(ROOT)),'sha256':hashlib.sha256(raw).hexdigest()})
        for case in sorted({r['case_id'] for r in data['rows']},key=lambda c:int(c[4:])):
            eligible=[r for r in data['rows'] if r['case_id']==case and r['arm']=='adaptive_trust' and r['certified_comparison']]
            row=min(eligible,key=lambda r:F(r['certified_comparison']['final_exact']))
            witness_path=(ROOT/row['certificate_reference']['path']).parent/'witness.json'
            source_path=BASE/'inputs'/case/'source_witness.json'
            source=json.loads(source_path.read_bytes());witness=json.loads(witness_path.read_bytes())
            record={'stage':stage,'case':case,'job_id':row['job_id'],'source':str(source_path.relative_to(ROOT)),
                    'candidate':str(witness_path.relative_to(ROOT)),
                    'source_sha256':hashlib.sha256(source_path.read_bytes()).hexdigest(),
                    'candidate_sha256':hashlib.sha256(witness_path.read_bytes()).hexdigest(),'thresholds':[]}
            for tol in (1e-7,1e-6,1e-5):
                a,aw=graph(source,tol);b,bw=graph(witness,tol)
                record['thresholds'].append({'distance_tolerance':tol,'source_pair_edges':len(a),
                    'candidate_pair_edges':len(b),'pair_edges_lost':len(a-b),'pair_edges_gained':len(b-a),
                    'source_wall_contacts':len(aw),'candidate_wall_contacts':len(bw),
                    'wall_contacts_lost':len(aw-bw),'wall_contacts_gained':len(bw-aw)})
            records.append(record)
    out={'scope':'Descriptive thresholded near-contact graphs; not exact contact, topology, novelty, or optimality certificates',
         'inputs':inputs,'records':records,'analysis_cpu_seconds':time.process_time()-begun}
    lines=['# Near-contact sensitivity analysis','','Same-label source versus best adaptive endpoint in each stage. Three absolute distance thresholds expose threshold sensitivity. This is floating geometric analysis, not proof of exact contacts, structural novelty, or local exhaustion. The selected best run is not a typical-run estimate.','','| Stage/count | Tolerance | Pair edges lost/gained | Wall contacts lost/gained |','|---|---:|---:|---:|']
    for r in records:
        for t in r['thresholds']:
            lines.append(f'| {r["stage"]}/{r["case"]} | {t["distance_tolerance"]:g} | {t["pair_edges_lost"]}/{t["pair_edges_gained"]} | {t["wall_contacts_lost"]}/{t["wall_contacts_gained"]} |')
    lines+=['',f'Analysis CPU: {out["analysis_cpu_seconds"]:.6f}s.']
    for suffix,raw in [('.json',(json.dumps(out,indent=2)+'\n').encode()),('.md',('\n'.join(lines)+'\n').encode())]:
        path=REPORT/('contact_sensitivity'+suffix)
        if path.exists():
            old=path.read_bytes();hist=REPORT/'history'/(hashlib.sha256(old).hexdigest()+'-'+path.name)
            hist.parent.mkdir(exist_ok=True);hist.write_bytes(old)
        path.write_bytes(raw)
    print(json.dumps({'cases':len(records),'analysis_cpu_seconds':out['analysis_cpu_seconds']}))

if __name__=='__main__':main()
