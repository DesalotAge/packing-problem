"""Parameterized staggered-row family: known lattice method, novelty unchecked.

For m,k positive integers, 0<=delta<=1, h^2 >= 4-delta^2:
 centers (1+2i+(j mod 2)delta, 1+jh), radii=1,
 side L=max(2m+delta, 2+(k-1)h), i=0..m-1,j=0..k-1.
"""
from __future__ import annotations
from fractions import Fraction
import json
import math
from pathlib import Path
import time
import numpy as np
from .search import atomic_json
from .verify import verify_witness


def outward_sqrt(q,denominator=10**30):
    q=Fraction(q)
    if q<0:raise ValueError('negative radicand')
    floor=math.isqrt(q.numerator*denominator**2//q.denominator)
    if floor*floor*q.denominator<q.numerator*denominator**2:floor+=1
    return Fraction(floor,denominator)


def staggered_witness(m,k,delta):
    m,k=int(m),int(k);delta=Fraction(delta)
    if m<1 or k<1 or not 0<=delta<=1:raise ValueError('invalid family parameters')
    h=outward_sqrt(4-delta*delta);side=max(2*m+delta,2+(k-1)*h)
    return {'family':'circles_in_square','n':m*k,'object_radius':'1','container':{'side':str(side)},
            'objects':[{'x':str(1+2*i+(j%2)*delta),'y':str(1+j*h),'r':'1'} for j in range(k) for i in range(m)],
            'construction':{'family':'staggered_rows','m':m,'k':k,'delta':str(delta),'h':str(h),
                            'novelty':'known lattice method; no novelty assumed'}}


def screen(catalog='catalog/instances.jsonl'):
    started=time.process_time();instances=[json.loads(line) for line in Path(catalog).read_text().splitlines()]
    matches={i['n']:i for i in instances if i['family']=='circles_in_square' and i.get('radii_mode','equal')=='equal' and 80<=i['n']<=400}
    parameters={};ds=np.arange(101)/100
    hs=np.sqrt(4-ds*ds)
    for n in range(80,401):
        best=None
        for m in range(1,n+1):
            if n%m:continue
            k=n//m;sides=np.maximum(2*m+ds,2+(k-1)*hs);index=int(np.argmin(sides));side=float(sides[index])
            candidate={'n':n,'m':m,'k':k,'delta':str(Fraction(index,100)),'numerical_side':side}
            if best is None or side<best['numerical_side']:best=candidate
        parameters[n]=best
    rows=[]
    for n,instance in matches.items():
        p=dict(parameters[n]);delta=Fraction(p['delta']);h=outward_sqrt(4-delta*delta)
        side=max(2*p['m']+delta,2+(p['k']-1)*h)
        lower=Fraction(instance['benchmark']['interval']['lower']);upper=Fraction(instance['benchmark']['interval']['upper'])
        p.update(instance_id=instance['id'],exact_side=str(side),benchmark_interval=instance['benchmark']['interval'],
                 source_url=instance['benchmark']['source_url'],beats_entire_benchmark_interval=side<lower,
                 relative_gap=float((side-upper)/upper))
        rows.append(p)
    rows.sort(key=lambda row:row['relative_gap'])
    example=rows[0] if rows else parameters[100]
    witness=staggered_witness(example['m'],example['k'],example['delta']);certificate=verify_witness(witness)
    atomic_json('results/structural/staggered-example.json',witness)
    atomic_json('results/structural/staggered-example.certificate.json',certificate)
    report={'family':'staggered_rows','parameter_domain':'m,k positive integers; rational delta in [0,1]; h>=sqrt(4-delta²)',
            'search':'For every n=80..400 and every integer factorization n=m*k, scan delta=j/100,j=0..100; compare exact rational outward-rounded side to canonical record intervals.',
            'formula':'n=m*k; L=max(2m+delta,2+(k-1)*sqrt(4-delta²)) (irrational h replaced by rational outward ceiling in witnesses)',
            'counts':{'n_values_scanned':321,'matched_benchmarks':len(rows),'potential_improvements':sum(r['beats_entire_benchmark_interval'] for r in rows)},
            'comparisons':rows,'best_parameters_all_n':list(parameters.values()),
            'example':{'parameters':example,'witness':'results/structural/staggered-example.json','certificate':certificate},
            'assessment':'Known staggered lattice extension. No infinite-family novelty is claimed. Each finite comparison is against downloaded source data; any apparent improvement requires source recheck.',
            'measured_process_cpu_seconds':time.process_time()-started}
    atomic_json('reports/structural_families.json',report)
    return report

if __name__=='__main__':
    r=screen();print(json.dumps({'counts':r['counts'],'cpu_seconds':r['measured_process_cpu_seconds'],'closest':r['comparisons'][:2]},indent=2))
