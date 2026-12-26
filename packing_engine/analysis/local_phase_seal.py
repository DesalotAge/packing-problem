"""Audit/backup a closed local-solver phase, or hash its final artifacts.

Never starts a numerical worker, modifies a queue, or reruns a geometry proof.
"""
import argparse,fcntl,hashlib,json,os,sqlite3,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
BASE=ROOT/'results/local_solver_phase'
REPORT=ROOT/'reports/local_solver_phase'

def sha(path):
    h=hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda:stream.read(1024*1024),b''):h.update(chunk)
    return h.hexdigest()

def audit():
    import psutil
    begun=time.process_time();directive=json.loads((BASE/'directive.json').read_bytes())
    assert directive['phase_closed'] and directive['pilot_closed']
    records=[];live=[];unknown=[];locks=[]
    try:
        for path in (ROOT/'results/queue.sqlite3',BASE/'queue.sqlite3'):
            lockpath=Path(str(path)+'.controller.lock')
            if lockpath.exists():
                lock=lockpath.open('r');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB);locks.append(lock)
            c=sqlite3.connect(f'file:{path}?mode=ro',uri=True);c.row_factory=sqlite3.Row
            pending=c.execute("select count(*) from jobs where status in ('queued','running')").fetchone()[0]
            running=c.execute("select count(*) from attempts where status='running'").fetchone()[0]
            reserved=c.execute('select sum(reserved) from pools').fetchone()[0]
            assert pending==running==reserved==0
            workers=c.execute('select pid,process_created from attempts where pid is not null').fetchall()
            for worker in workers:
                try:
                    p=psutil.Process(worker['pid'])
                    if worker['process_created'] is not None and abs(p.create_time()-worker['process_created'])<.1:
                        live.append({'pid':p.pid,'queue':str(path.relative_to(ROOT)),'identity':'recorded worker'})
                except psutil.NoSuchProcess:pass
                except psutil.AccessDenied:unknown.append({'pid':worker['pid'],'scope':'recorded worker identity'})
            records.append({'path':str(path.relative_to(ROOT)),'queued_or_running_jobs':pending,
                            'running_attempts':running,'reserved_cpu':reserved,'recorded_worker_identities':len(workers)})
            c.close()
        for p in psutil.process_iter(['pid','cmdline']):
            if p.pid==os.getpid():continue
            try:
                command=' '.join(p.info['cmdline'] or [])
                if any(s in command for s in ('packing_engine.local_solver_phase','packing_engine.scheduler','packing_engine.cli')):
                    live.append({'pid':p.pid,'identity':'matching packing controller command'})
            except (psutil.AccessDenied,psutil.NoSuchProcess):pass
        assert not live and not unknown,(live,unknown)
        dest=BASE/'queue.final.sqlite3';assert not dest.exists(),'Preserve existing sealed backup'
        src=sqlite3.connect(f'file:{BASE / "queue.sqlite3"}?mode=ro',uri=True);out=sqlite3.connect(dest)
        src.backup(out);check=out.execute('pragma integrity_check').fetchone()[0];assert check=='ok';out.close();src.close()
        result={'created_unix':time.time(),'passed':True,'queues':records,'live_matching_processes':live,
                'unresolved_recorded_process_identities':unknown,'controller_locks_acquired':True,
                'sqlite_backup':str(dest.relative_to(ROOT)),'sqlite_backup_sha256':sha(dest),'sqlite_integrity_check':check,
                'no_scheduled_search_jobs':True,'no_controller_or_recorded_worker_remains':True,
                'process_scan_scope':'Recorded worker PID plus creation-time identities in both queues, and accessible packing-controller commands; unrelated processes are not stopped.',
                'cpu_seconds':time.process_time()-begun,'budget_coverage':'prepaid300-second setup/manual allowance'}
        (REPORT/'shutdown_audit.json').write_text(json.dumps(result,indent=2)+'\n')
        return result
    finally:
        for lock in locks:fcntl.flock(lock,fcntl.LOCK_UN);lock.close()

def manifest():
    begun=time.process_time();assert json.loads((REPORT/'shutdown_audit.json').read_bytes())['passed']
    dest=BASE/'final_manifest.json';assert not dest.exists(),'Do not overwrite sealed manifest'
    paths=set(BASE.rglob('*'))|set(REPORT.rglob('*'))|{ROOT/'LOCAL_SOLVER_PHASE_REPORT.md'}
    paths.update((ROOT/'packing_engine').glob('local_*.py'));paths.update((ROOT/'tests').glob('test_local_*.py'))
    files=[]
    for path in sorted(paths):
        if path==dest or not path.is_file() or path.is_symlink() or '__pycache__' in path.parts or path.name.endswith(('-wal','-shm','.lock')):continue
        files.append({'path':str(path.relative_to(ROOT)),'bytes':path.stat().st_size,'sha256':sha(path)})
    result={'created_unix':time.time(),'scope':'New local-solver phase artifacts, reports, source and tests; excludes runtime caches, WAL/SHM, controller lock and this self-referential manifest.',
            'prior_archive_manifest':'results/final_repository_manifest.json','prior_manifest_sha256':sha(ROOT/'results/final_repository_manifest.json'),
            'files':files,'file_count':len(files),'total_bytes':sum(f['bytes'] for f in files),
            'cpu_seconds':time.process_time()-begun,'budget_coverage':'prepaid300-second setup/manual allowance'}
    dest.write_text(json.dumps(result,indent=2)+'\n');return {k:v for k,v in result.items() if k!='files'}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('command',choices=['audit','manifest']);a=p.parse_args()
    print(json.dumps(audit() if a.command=='audit' else manifest(),indent=2))

if __name__=='__main__':main()
