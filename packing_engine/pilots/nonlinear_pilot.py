"""24 nominal CPU-second comparison against frozen fixed-angle search."""
from __future__ import annotations
import os
for name in ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','NUMEXPR_NUM_THREADS','VECLIB_MAXIMUM_THREADS'):
    os.environ[name]='1'
import resource
resource.setrlimit(resource.RLIMIT_CPU,(35,35))
import hashlib,json,time
from pathlib import Path
from ..search import run_search,atomic_json
from ..nonlinear_polygons import run_nonlinear
from ..verify import verify_instance


def main(snapshot_directory=None):
    started=time.process_time();directory=Path('results/pilots/nonlinear');directory.mkdir(parents=True,exist_ok=True)
    catalog={i['id']:i for i in map(json.loads,Path('catalog/instances.jsonl').read_text().splitlines())}
    names=['dom-in-cir-5','tri-in-cir-7','tri-in-cir-12'];snapshots={}
    report={'design':'Current screening checkpoint snapshot; same initial poses and size for each method and seed; 2 CPU seconds per run; two seeds per instance. Frozen baseline versus joint-angle rotating-SAT SLSQP.',
            'seeds':[77,91],'seconds_per_run':2,'snapshot_hashes':{},'runs':[],'hard_process_cpu_limit':35}
    for name in names:
        source=(Path(snapshot_directory)/(name+'-snapshot.json')) if snapshot_directory else (Path('results/checkpoints')/(name+'.json'))
        data=source.read_bytes();state=json.loads(data)
        snapshots[name]=state;report['snapshot_hashes'][name]=hashlib.sha256(data).hexdigest()
        atomic_json(directory/(name+'-snapshot.json'),state)
    for name in names:
        instance=catalog[name];state=snapshots[name]
        for seed in report['seeds']:
            for method in ('frozen_fixed_angle','joint_angle_slsqp'):
                checkpoint=directory/f'{name}-{seed}-{method}.json'
                if method=='frozen_fixed_angle':
                    initial=dict(state);initial['seed']=-1;atomic_json(checkpoint,initial)
                    result=run_search(instance,seed,2,checkpoint)
                else:result=run_nonlinear(instance,seed,2,checkpoint,state)
                certificate=verify_instance(result['witness'],instance)
                atomic_json(checkpoint.with_suffix('.certificate.json'),certificate)
                row={'instance_id':name,'method':method,'seed':seed,'start_objective':state['best_size'],
                     'objective':result['objective'],'objective_gain':state['best_size']-result['objective'],
                     'search_cpu_seconds':result['cpu_seconds'],'verified':certificate['valid'],
                     'verification_errors':certificate['errors'],'benchmark_interval':instance['benchmark']['interval'],
                     'checkpoint':str(checkpoint),'iterations':result['iteration'],'operators':result['operators']}
                report['runs'].append(row);report['measured_process_cpu_seconds']=time.process_time()-started
                atomic_json('reports/nonlinear_polygon_pilot.json',report)
    report['measured_process_cpu_seconds']=time.process_time()-started
    atomic_json('reports/nonlinear_polygon_pilot.json',report)
    print(json.dumps({'cpu_seconds':report['measured_process_cpu_seconds'],'runs':[{k:r[k] for k in ['instance_id','method','seed','objective','objective_gain','verified']} for r in report['runs']]},indent=2))

if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser();parser.add_argument('--snapshot-directory');args=parser.parse_args();main(args.snapshot_directory)
