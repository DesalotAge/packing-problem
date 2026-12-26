"""Single-machine spawn workers, crash recovery, hard CPU caps, checkpoints."""
import fcntl
import json
import math
import multiprocessing as mp
import os
from pathlib import Path
import resource
import signal
import time
import traceback

from . import budget

THREAD_ENV = ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','NUMEXPR_NUM_THREADS',
              'VECLIB_MAXIMUM_THREADS','BLIS_NUM_THREADS')
for _name in THREAD_ENV:
    os.environ[_name] = '1'


def atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    temporary = path.with_suffix(path.suffix+f'.{os.getpid()}.tmp')
    temporary.write_text(json.dumps(value,indent=2,sort_keys=True)+'\n')
    os.replace(temporary,path)


def worker(db_path, job, root):
    # The cap includes imports, every native thread, and process startup CPU.
    os.setsid()
    cap = max(1, math.floor(job['allocation'])-1)
    resource.setrlimit(resource.RLIMIT_CPU,(max(1,cap-1),cap))
    import sys
    def forbid_unbudgeted_children(event,args):
        if event in ('os.fork','os.forkpty','os.posix_spawn','os.system','subprocess.Popen'):
            raise RuntimeError('Numerical worker subprocess creation requires a separate CPU reservation')
    sys.addaudithook(forbid_unbudgeted_children)
    aid = job['attempt_id']
    db = budget.connect(db_path)
    import psutil
    budget.heartbeat(db,aid,time.process_time(),os.getpid(),psutil.Process().create_time())
    checkpoint = Path(root)/'results'/'checkpoints'/f"{job['instance_id']}.json"
    if job['round']==4 and job['kind']=='search':
        # Finalist replicas use independent seeds, each with its own file.
        import shutil
        replica_path=checkpoint.with_name(f"{job['instance_id']}-r4-{job['seed']}.json")
        if not replica_path.exists() and checkpoint.exists():shutil.copyfile(checkpoint,replica_path)
        checkpoint=replica_path
    output = Path(root)/'results'/'attempt_payloads'/f'{aid}.json'
    last = [0.0]
    def progress(*args,**kwargs):
        cpu = time.process_time()
        if cpu-last[0]>0.5:
            budget.heartbeat(db,aid,cpu)
            last[0]=cpu
    try:
        if job['kind']=='isolated_replay':
            from .isolated_replay import exec_replay
            db.close()
            # Replace this already reserved PID; no child and no second pool.
            exec_replay(db_path,job,root)
        elif job['kind'].startswith('test'):
            start = time.process_time()
            previous = json.loads(checkpoint.read_text()) if checkpoint.exists() else {'iterations':0}
            previous['iterations'] += 1
            atomic_json(checkpoint,previous)
            if job['kind']=='test_crash':
                os._exit(17)
            while time.process_time()-start < min(0.8,job['allocation']/4):
                sum(i*i for i in range(3000))
                progress()
            result = {'restored_iterations':previous['iterations'],'pid':os.getpid()}
        elif job['kind']=='certify_l_container':
            from .verify_l_container_v1 import verify_instance
            witness = json.loads(Path(job['instance']['witness_path']).read_text())
            result = verify_instance(witness,job['instance']['canonical_instance'])
        elif job['kind']=='certify':
            from .verify import verify_instance
            witness = json.loads(Path(job['instance']['witness_path']).read_text())
            result = verify_instance(witness,job['instance']['canonical_instance'])
        else:
            from .search import run_search
            remaining = max(0.05,job['allocation']-time.process_time()-4)
            if job['instance'].get('search_method')=='l42-source-branch-v1':
                from .l42_source_branch_v1 import run_source_branch
                result=run_source_branch(job['instance'],job['seed'],remaining,str(checkpoint),progress)
            elif job['instance'].get('search_method')=='l-diagram-variant-v1':
                from .l_diagram_variant_v1 import run_variant
                result=run_variant(job['instance'],job['seed'],remaining,str(checkpoint),progress)
            elif job['instance'].get('search_method')=='l-container-search-v1':
                from .l_container_search_v1 import run_l_container
                result=run_l_container(job['instance'],job['seed'],remaining,str(checkpoint),progress)
            elif job['instance'].get('search_method')=='square-structures-v1':
                from .square_structures_v1 import run_structures
                result=run_structures(job['instance'],job['seed'],remaining,str(checkpoint),progress)
            elif job['instance'].get('search_method')=='polygon-continuation-v1':
                from .polygon_continuation_v1 import run_continuation
                result=run_continuation(job['instance'],job['seed'],remaining,str(checkpoint),progress_callback=progress)
            elif job['instance'].get('search_method')=='lp-backtracking-v1':
                from .lp_backtracking_v1 import run_backtracking
                result=run_backtracking(job['instance'],job['seed'],remaining,str(checkpoint),progress)
            elif job['instance'].get('search_method')=='annular-search-v1':
                from .annular_search_v1 import run_annular
                result=run_annular(job['instance'],job['seed'],remaining,str(checkpoint),progress)
            elif job['instance'].get('search_method')=='joint_angle_slsqp':
                from .nonlinear_polygons import run_nonlinear
                state=json.loads(checkpoint.read_text()) if checkpoint.exists() else None
                if not state or 'best_poses' not in state:
                    state=run_search(job['instance'],job['seed'],min(1.,remaining/4),str(checkpoint),progress)
                remaining=max(0.05,job['allocation']-time.process_time()-4)
                result=run_nonlinear(job['instance'],job['seed'],remaining,str(checkpoint),state,progress)
            else:
                result = run_search(job['instance'],job['seed'],remaining,str(checkpoint),progress)
        atomic_json(output,{'result':result,'cpu':time.process_time(),'error':None})
    except BaseException:
        atomic_json(output,{'result':None,'cpu':time.process_time(),'error':traceback.format_exc()})
    finally:
        db.close()


def recover(db):
    """Called under exclusive controller flock, so old controllers cannot race us."""
    import psutil
    for a in db.execute("SELECT * FROM attempts WHERE status='running'").fetchall():
        if a['pid']:
            try:
                p=psutil.Process(a['pid'])
                if a['process_created'] and abs(p.create_time()-a['process_created'])<0.01:
                    # Owned worker process identity checked before killing descendants.
                    for child in p.children(recursive=True):
                        child.kill()
                    p.kill()
                    try: p.wait(timeout=5)
                    except psutil.TimeoutExpired: pass
            except psutil.NoSuchProcess:
                pass
        budget.settle(db,a['id'],a['measured_cpu'],error='Abandoned attempt recovered; full reservation charged',crashed=True,retry=True)


def run(db_path, root='.', workers=None, stop_file=None, on_complete=None, phase='search', poll_seconds=5.0, report_seconds=300.0):
    import psutil
    root=Path(root).resolve()
    workers=workers or max(1,(os.cpu_count() or 2)-1)
    db=budget.connect(db_path)
    lock=open(str(db_path)+'.controller.lock','a+')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    ctx=mp.get_context('spawn')
    active={}
    baseline_children=resource.getrusage(resource.RUSAGE_CHILDREN)
    baseline_self=time.process_time()
    # Durable 30-second administrative leases survive crashes without consuming
    # all future controller budget. SIGXCPU uses the default terminating action;
    # its limit is extended only AFTER the next lease is atomically charged.
    # Keep hard limit infinite so spawned numerical jobs can set their own cap.
    admin_cap=0.0
    prior_rlimit=resource.getrlimit(resource.RLIMIT_CPU)
    def admin_lease():
        nonlocal admin_cap
        with budget.transaction(db):
            admin=db.execute("SELECT * FROM pools WHERE name='admin'").fetchone()
            available=admin['limit_cpu']-admin['charged']-admin['reserved']
            if available < 10: return False
            lease=min(30,available)
            db.execute("UPDATE pools SET charged=charged+? WHERE name='admin'",(lease,))
        admin_cap+=lease
        resource.setrlimit(resource.RLIMIT_CPU,(max(1,math.floor(baseline_self+admin_cap-2)),prior_rlimit[1]))
        return True
    if not admin_lease(): raise RuntimeError('Administrative CPU budget exhausted')
    stopping=False
    last_report=0.0
    def stop(signum,frame):
        nonlocal stopping
        stopping=True
    old_signals={s:signal.signal(s,stop) for s in (signal.SIGTERM,signal.SIGINT)}
    try:
        recover(db)
        while True:
            if stop_file and Path(stop_file).exists(): stopping=True
            if time.process_time()-baseline_self>admin_cap-5:
                if not admin_lease(): stopping=True
            while not stopping and len(active)<workers:
                job=budget.claim(db)
                if job is None: break
                p=ctx.Process(target=worker,args=(str(db_path),job,str(root)))
                p.start()
                try:
                    created=psutil.Process(p.pid).create_time()
                except psutil.NoSuchProcess:
                    created=None
                budget.heartbeat(db,job['attempt_id'],0,p.pid,created)
                active[p.pid]={'process':p,'job':job,'cpu':0.0,'created':created,'last_progress':time.monotonic()}
            for pid,state in list(active.items()):
                p,job=state['process'],state['job']
                try:
                    proc=psutil.Process(pid)
                    if state['created'] is not None and abs(proc.create_time()-state['created'])>.01:
                        raise psutil.NoSuchProcess(pid)
                    cpu=proc.cpu_times()
                    total=cpu.user+cpu.system
                    descendants=proc.children(recursive=True)
                    for child in descendants:
                        t=child.cpu_times(); total+=t.user+t.system
                    if descendants:
                        # Search engines are deliberately single-process: an
                        # unexpected descendant has no separate reservation.
                        for child in descendants: child.kill()
                        p.kill()
                    if total>state['cpu']+0.02: state['last_progress']=time.monotonic()
                    state['cpu']=max(state['cpu'],total)
                    budget.heartbeat(db,job['attempt_id'],state['cpu'])
                    if total>job['allocation']-2 or stopping or time.monotonic()-state['last_progress']>300:
                        p.kill()
                except psutil.NoSuchProcess:
                    pass
                if not p.is_alive():
                    p.join()
                    path=root/'results'/'attempt_payloads'/f"{job['attempt_id']}.json"
                    payload=json.loads(path.read_text()) if path.exists() else None
                    measured=max(state['cpu'],payload.get('cpu',0) if payload else 0)
                    budget.settle(db,job['attempt_id'],measured,
                                  result=payload['result'] if payload else None,
                                  error=payload['error'] if payload else f'Worker exited {p.exitcode}; checkpoint preserved',
                                  crashed=not payload,retry=not payload and not stopping and job['kind']!='test_crash',
                                  stopped=not payload and stopping)
                    if on_complete and payload and payload['result']:
                        try:
                            on_complete(db,job,payload['result'],root)
                        except Exception:
                            db.execute('INSERT INTO events VALUES (?,?,?)',(time.time(),'completion_callback_error',json.dumps({'job_id':job['id'],'traceback':traceback.format_exc()})))
                    del active[pid]
            if time.monotonic()-last_report>report_seconds:
                if (root/'catalog/instances.jsonl').exists():
                    from .reporting import export
                    export(db,root,phase=phase)
                last_report=time.monotonic()
            if not active:
                if stopping or not db.execute("SELECT 1 FROM jobs j JOIN pools p ON j.pool=p.name WHERE j.status='queued' AND j.allocation<=p.limit_cpu-p.charged-p.reserved LIMIT 1").fetchone(): break
            time.sleep(poll_seconds)
    finally:
        for state in active.values():
            if state['process'].is_alive():state['process'].kill()
            state['process'].join()
            budget.settle(db,state['job']['attempt_id'],state['cpu'],error='Controller stopped',crashed=True,stopped=True)
        used=time.process_time()-baseline_self
        children=resource.getrusage(resource.RUSAGE_CHILDREN)
        measured_children=children.ru_utime+children.ru_stime-baseline_children.ru_utime-baseline_children.ru_stime
        with budget.transaction(db):
            db.execute("INSERT INTO events VALUES (?,?,?)",(time.time(),'controller_cpu',json.dumps({'self_cpu':used,'reaped_worker_cpu':measured_children})))
        resource.setrlimit(resource.RLIMIT_CPU,prior_rlimit)
        for s,handler in old_signals.items(): signal.signal(s,handler)
        fcntl.flock(lock,fcntl.LOCK_UN); lock.close(); db.close()
