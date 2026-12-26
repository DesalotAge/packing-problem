"""Controlled, reproducible small operator comparison (48 search CPU-seconds)."""
from __future__ import annotations
import argparse
import copy
import json
from pathlib import Path
import time
import numpy as np
from ..search import run_search, atomic_json


def run(catalog='catalog/instances.jsonl', output='reports/operator_pilot.json'):
    started=time.process_time();instances=[json.loads(line) for line in Path(catalog).read_text().splitlines()]
    chosen=[]
    for family,mode in [('circles_in_circle','equal'),('circles_in_square','equal'),('circles_in_circle','prescribed')]:
        candidates=[i for i in instances if i['family']==family and i.get('radii_mode')==mode and i.get('coordinates_path')]
        if candidates:chosen.append(min(candidates,key=lambda i:i['n']))
    methods={'linear':['linear_polish'],'soft':['compression','perturb_polish'],
             'topology':['contact_mutation','boundary_rearrangement','remove_reinsert'],'annealing':['anneal']}
    report={'design':'Same source configuration plus independently reproducible Gaussian center noise for every method at each instance/seed; 2 CPU seconds per method. These are recovery tests, not novelty claims.',
            'noise_sigma_in_unit_radius':.001,'seconds_per_run':2,'seeds':[17,31],'runs':[]}
    for original in chosen:
        for seed in report['seeds']:
            source=json.loads(Path(original['coordinates_path']).read_text());rng=np.random.default_rng(seed)
            for obj in source['objects']:
                obj['x']=format(float(obj['x'])+rng.normal(0,.001),'.17g')
                obj['y']=format(float(obj['y'])+rng.normal(0,.001),'.17g')
            for method,operators in methods.items():
                instance=copy.deepcopy(original);instance['coordinates_path']=None;instance['initial_witness']=source;instance['search_operators']=operators
                checkpoint=Path('results/pilots')/f"{original['id']}-{seed}-{method}.json"
                if checkpoint.exists():checkpoint.unlink()
                result=run_search(instance,seed,2,checkpoint)
                record={'instance_id':original['id'],'seed':seed,'method':method,'operators':operators,
                        'initial_objective':result['round_start_objective'],'final_objective':result['objective'],
                        'objective_gain':result['objective_gain'],'cpu_seconds':result['cpu_seconds'],
                        'source_bound':original['benchmark']['value'],'checkpoint':str(checkpoint)}
                report['runs'].append(record);report['measured_process_cpu_seconds']=time.process_time()-started
                atomic_json(output,report)
    report['method_summary']={}
    for method in methods:
        rows=[r for r in report['runs'] if r['method']==method]
        report['method_summary'][method]={'runs':len(rows),'objective_gain_sum':sum(r['objective_gain'] for r in rows),
                                         'cpu_seconds':sum(r['cpu_seconds'] for r in rows),
                                         'mean_relative_residual':float(np.mean([(r['final_objective']-float(r['source_bound']))/float(r['source_bound']) for r in rows]))}
    report['measured_process_cpu_seconds']=time.process_time()-started
    atomic_json(output,report);return report

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--catalog',default='catalog/instances.jsonl');parser.add_argument('--output',default='reports/operator_pilot.json');args=parser.parse_args()
    result=run(args.catalog,args.output);print(json.dumps({'cpu_seconds':result['measured_process_cpu_seconds'],'methods':result['method_summary']},indent=2))
