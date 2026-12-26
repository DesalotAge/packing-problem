"""Small, explicitly charged adaptive pilot; never a campaign-wide default."""
import os
for name in ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','NUMEXPR_NUM_THREADS','VECLIB_MAXIMUM_THREADS'):
    os.environ[name]='1'
import json
from pathlib import Path
import resource
import signal
import sqlite3
import time


def main():
    import psutil
    root=Path(__file__).resolve().parents[2]
    os.chdir(root)
    started=time.process_time()
    resource.setrlimit(resource.RLIMIT_CPU,(14,15))
    db=sqlite3.connect(root/'results/queue.sqlite3');db.row_factory=sqlite3.Row
    suspended=None
    for row in db.execute("SELECT a.pid,a.process_created,a.id,j.instance_id FROM attempts a JOIN jobs j ON j.id=a.job_id WHERE a.status='running' AND j.kind='search' ORDER BY a.measured_cpu"):
        try:
            p=psutil.Process(row['pid'])
            if abs(p.create_time()-row['process_created'])<.01:
                p.suspend();suspended=p
                record={'pid':p.pid,'process_created':p.create_time(),'instance_id':row['instance_id'],'suspended_at':time.time()}
                (root/'results/tiling_pilot_suspended_worker.json').write_text(json.dumps(record))
                break
        except psutil.NoSuchProcess:pass
    if suspended is None:raise RuntimeError('No owned worker found to suspend; pilot not started')
    def timeout(signum,frame):raise TimeoutError('Pilot CPU safety limit reached')
    signal.signal(signal.SIGXCPU,timeout)
    try:
        from ..nonlinear_polygons import run_nonlinear
        from ..verify import verify_instance, compare_bound
        instance=next(json.loads(s) for s in (root/'catalog/instances.jsonl').read_text().splitlines() if json.loads(s)['id']=='tri-in-cir-12')
        state=json.loads((root/'results/pilots/tri-in-cir-12-tiling.json').read_text())
        runs=[]
        for seed in (17,31,47):
            path=root/f'results/pilots/tri12-tiling-joint-{seed}.json'
            result=run_nonlinear(instance,seed,3,str(path),state)
            certificate=verify_instance(result['witness'],instance)
            path.with_suffix('.certificate.json').write_text(json.dumps(certificate,indent=2)+'\n')
            comparison=compare_bound(certificate['objective'],instance['benchmark']['interval']) if certificate['valid'] else None
            runs.append({'seed':seed,'objective':result['objective'],'valid':certificate['valid'],
                         'comparison':comparison,'checkpoint':str(path.relative_to(root)),'cpu_seconds':result['cpu_seconds']})
        report={'instance_id':instance['id'],'initial_objective':state['best_size'],'benchmark':instance['benchmark'],
                'runs':runs,'measured_process_cpu_seconds':time.process_time()-started,
                'budget_source':'remaining allowance in 60-second adaptive_algorithm_pilot_reservation; hard cap15seconds'}
        (root/'reports/tiling_joint_pilot.json').write_text(json.dumps(report,indent=2)+'\n')
        print(json.dumps(report),flush=True)
    finally:
        if suspended:
            try:suspended.resume()
            except psutil.NoSuchProcess:pass
            record['resumed_at']=time.time()
            (root/'results/tiling_pilot_suspended_worker.json').write_text(json.dumps(record))
        db.close()


if __name__=='__main__':main()
