"""Read-only accounts and explicit evidence-gated transitions for the new phase."""
import argparse,fcntl,json,sqlite3,time,hashlib
from pathlib import Path
from . import budget
from .local_solver_phase import BASE,DB,REPORT,read,save,sha

def account():
    c=sqlite3.connect(f'file:{DB}?mode=ro',uri=True);c.row_factory=sqlite3.Row
    pools=[dict(x) for x in c.execute('select * from pools')]
    controllers=[json.loads(x[0]) for x in c.execute("select payload from events where type='controller_cpu'")]
    attempts=[dict(x) for x in c.execute('select status,count(*) count,sum(measured_cpu) measured_cpu,sum(charged_cpu) charged_cpu,min(started) first_start,max(finished) last_finish from attempts group by status')]
    jobs=[dict(x) for x in c.execute('select kind,status,count(*) count from jobs group by kind,status')]
    totals={'charged_cpu':sum(p['charged'] for p in pools),'reserved_cpu':sum(p['reserved'] for p in pools),'cap_cpu':sum(p['limit_cpu'] for p in pools)}
    assert totals['charged_cpu']+totals['reserved_cpu']<=totals['cap_cpu']<=86400
    closed=sum(x['self_cpu']+x['reaped_worker_cpu'] for x in controllers)
    c.close()
    return {'created_unix':time.time(),'pools':pools,'totals':totals,'jobs':jobs,'attempts':attempts,'closed_controller_process_tree_cpu':closed,'closed_controller_sessions':len(controllers),'overlap_warning':'Do not add attempt CPU to controller child CPU. Closed-controller coverage excludes a currently running controller, and prepaid setup/manual CPU is not all separately measured.','directive':read(BASE/'directive.json')}

def transition(decision_path,extend=False,close=False):
    lock=open(str(DB)+'.controller.lock','a+');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    try:
        state=account();d=state['directive'];db=budget.connect(DB)
        assert state['totals']['reserved_cpu']==0
        assert db.execute("select count(*) from jobs where status in ('queued','running')").fetchone()[0]==0
        assert db.execute("select count(*) from attempts where status='running'").fetchone()[0]==0
        decision=read(decision_path);assert decision.get('evidence_paths')
        evidence={p:sha(Path(p)) for p in decision['evidence_paths']}
        if extend:
            assert not d['phase_closed'] and not d['pilot_closed']
            assert state['totals']['cap_cpu']<=43200 and state['totals']['charged_cpu']<=43200
            assert decision.get('authorize_bounded_additional_runs') is True
            pilot=BASE/'pilot_close_account.json';assert not pilot.exists();save(pilot,state)
            with budget.transaction(db):
                for name,limit in [('search',72000),('certification',12000),('admin',2400)]:db.execute('update pools set limit_cpu=? where name=?',(limit,name))
                db.execute('insert into events values(?,?,?)',(time.time(),'evidence_gated_phase_extension',json.dumps({'decision_path':str(decision_path),'decision_sha256':sha(decision_path),'evidence_sha256':evidence,'pilot_charged_cpu':state['totals']['charged_cpu'],'new_total_cap':86400})))
            d.update(pilot_closed=True,pilot_closed_unix=time.time(),pilot_charged_cpu=state['totals']['charged_cpu'])
        if close:
            assert not d['phase_closed']
            with budget.transaction(db):db.execute('insert into events values(?,?,?)',(time.time(),'phase_complete',json.dumps({'decision_path':str(decision_path),'decision_sha256':sha(decision_path),'evidence_sha256':evidence})))
            d.update(phase_closed=True,phase_closed_unix=time.time(),shutdown_check='No controller lock holder, no queued/running jobs or attempts, zero reservations')
            if not d['pilot_closed']:
                d.update(pilot_closed=True,pilot_closed_unix=d['phase_closed_unix'],
                         pilot_charged_cpu=state['totals']['charged_cpu'],
                         closed_within_initial_pilot=True)
        save(BASE/'directive.json',d);db.close()
        result=account();save(REPORT/('final_account.json' if close else 'post_pilot_account.json'),result)
        return result
    finally:fcntl.flock(lock,fcntl.LOCK_UN);lock.close()

def main():
    p=argparse.ArgumentParser();p.add_argument('command',choices=['account','extend','close']);p.add_argument('--decision');a=p.parse_args()
    if a.command=='account':r=account()
    else:r=transition(a.decision,extend=a.command=='extend',close=a.command=='close')
    print(json.dumps(r,indent=2))
if __name__=='__main__':main()
