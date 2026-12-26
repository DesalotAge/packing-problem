"""Read-only CPU coverage audit. Never adds overlapping worker measurements."""
import argparse,collections,datetime,fcntl,hashlib,json,os,sqlite3,time
from pathlib import Path


def utc(t):return datetime.datetime.fromtimestamp(t,datetime.timezone.utc).isoformat() if t is not None else None


def build(root=Path('.'),final=False):
    root=Path(root);start=time.process_time();now=time.time()
    db=sqlite3.connect(root/'results/queue.sqlite3');db.row_factory=sqlite3.Row
    pools=[dict(r) for r in db.execute('SELECT * FROM pools ORDER BY name')]
    attempts=[dict(r) for r in db.execute('SELECT id,status,measured_cpu,charged_cpu,started,finished,pid,process_created FROM attempts ORDER BY started,id')]
    events=[{'rowid':r['rowid'],'time':r['time'],'type':r['type'],'payload':json.loads(r['payload'])} for r in db.execute('SELECT rowid,* FROM events ORDER BY rowid')]
    jobs=dict(db.execute('SELECT status,count(*) FROM jobs GROUP BY status'));db.close()
    controllers=[{'event_rowid':e['rowid'],'finished_unix':e['time'],**e['payload']} for e in events if e['type']=='controller_cpu']
    controller_cpu=sum(e['self_cpu']+e['reaped_worker_cpu'] for e in controllers)
    attempt_cpu=sum(a['measured_cpu'] for a in attempts)
    by_status={}
    for status in sorted({a['status'] for a in attempts}):
        aa=[a for a in attempts if a['status']==status]
        by_status[status]={'count':len(aa),'measured_cpu':sum(a['measured_cpu'] for a in aa),'charged_cpu':sum(a['charged_cpu'] for a in aa)}
    manual=[]
    for e in events:
        p=e['payload']
        if 'measured_process_cpu' not in p:continue
        manual.append({'event_rowid':e['rowid'],'event_type':e['type'],'event_time':e['time'],
                       'batch_id':p.get('batch_id'),'purpose':p.get('purpose'),'share':p.get('share'),
                       'reported_cpu':p['measured_process_cpu'],'measurement_status':p.get('measurement_status','reported measurement; nesting not assumed absent')})
    allowances=[{'event_rowid':e['rowid'],'event_type':e['type'],'payload':e['payload']} for e in events if 'allowance' in e['type'] or 'reservation' in e['type']]
    lock_free=False
    lock_path=root/'results/queue.sqlite3.controller.lock'
    if lock_path.exists():
        with lock_path.open() as lock:
            try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB);lock_free=True;fcntl.flock(lock,fcntl.LOCK_UN)
            except BlockingIOError:pass
    running=sum(a['status']=='running' for a in attempts);reserved=sum(p['reserved'] for p in pools)
    first=min((a['started'] for a in attempts),default=None);last=max((a['finished'] for a in attempts if a['finished'] is not None),default=None)
    last_controller=max((e['finished_unix'] for e in controllers),default=None)
    process_audit={'available':False,'live_controllers':[],'live_recorded_workers':[],'error':None}
    try:
        import psutil
        known={a['pid']:a['process_created'] for a in attempts if a['pid'] is not None}
        for process in psutil.process_iter(['pid','ppid','cmdline','create_time']):
            try:
                info=process.info;args=info['cmdline'] or []
                is_controller=any(args[i]=='-m' and (args[i+1] in ('packing_engine.campaign','packing_engine.scheduler') or (args[i+1]=='packing_engine' and i+2<len(args) and args[i+2] in ('campaign','run'))) for i in range(len(args)-1))
                if is_controller:process_audit['live_controllers'].append(info)
                if process.pid in known and (known[process.pid] is None or abs(info['create_time']-known[process.pid])<.00001):
                    process_audit['live_recorded_workers'].append(info)
            except (psutil.NoSuchProcess,psutil.ZombieProcess):continue
        process_audit['available']=True
    except (ImportError,PermissionError,ProcessLookupError,Exception) as error:
        process_audit['error']=str(error)
    shutdown=bool(lock_free and process_audit['available'] and not process_audit['live_controllers'] and not process_audit['live_recorded_workers'] and running==0 and reserved==0 and jobs.get('queued',0)==0 and last is not None and last_controller is not None and last_controller>=last)
    if final and not shutdown:raise RuntimeError('Final resource audit requires released controller lock, no queued/running work, zero reservation and closing CPU event after last attempt')
    charged=sum(p['charged'] for p in pools);committed=charged+reserved;limit=sum(p['limit_cpu'] for p in pools)
    endpoint=last_controller if shutdown else now
    goal_path=root/'reports/goal_lifecycle_snapshot.json';goal_wall=None
    if goal_path.exists():
        goal=json.loads(goal_path.read_text());created=goal['created_at_unix']
        goal_wall={'created_at_unix':created,'created_at_utc':utc(created),
                   'elapsed_to_endpoint_seconds':endpoint-created,'endpoint_unix':endpoint,
                   'source_path':str(goal_path.relative_to(root)),
                   'source_sha256':hashlib.sha256(goal_path.read_bytes()).hexdigest(),
                   'interpretation':'Elapsed from the goal service creation timestamp, not the first shell/tool invocation. Earlier bootstrap remains unobserved; this wall span is not CPU time.'}
    report={'schema_version':'final-resource-accounting-v1','snapshot_unix':now,'snapshot_at':utc(now),'shutdown_confirmed':shutdown,
            'pools':pools,'global_budget_cpu':limit,'conservative_charged_cpu':charged,'conservative_committed_cpu':committed,
            'conservative_budget_remaining_cpu':limit-committed,'closed_controller_measurements':controllers,
            'closed_controller_process_tree_cpu':controller_cpu,'closed_controller_self_cpu':sum(e['self_cpu'] for e in controllers),
            'closed_controller_reaped_children_cpu':sum(e['reaped_worker_cpu'] for e in controllers),
            'attempt_measurements':{'by_status':by_status,'total_cpu':attempt_cpu,'overlaps_controller_children':True,'added_to_controller_total':False},
            'manual_measurements':{'events':manual,'sum_of_reported_fields_not_an_aggregate':sum(e['reported_cpu'] for e in manual),
                                   'added_to_controller_total':False,'reason':'These separately logged subprocess costs can be nested or estimated. No unproved disjointness/deduplication is used.'},
            'allowance_events':allowances,'measured_coverage_lower_bound_cpu':max(controller_cpu,attempt_cpu),
            'actual_aggregate_cpu_exact':None,
            'unmeasured_scope':['Some infrastructure/bootstrap imports, source tooling and standalone development/reporting were covered by charged allowances rather than complete process-tree timing.',
                                'Closed controller CPU uses RUSAGE_CHILDREN after reaping plus controller process_time delta. It excludes controller imports before its baseline and very small final cleanup after recording.',
                                'Manual timing reports provide additional evidence but are not summed into the aggregate without proving non-overlap.',
                                'Charged reservations are conservative budget consumption, not measured execution time.'],
            'wall':{'earliest_attempt_unix':first,'earliest_attempt_at':utc(first),'latest_finished_attempt_unix':last,
                    'latest_finished_attempt_at':utc(last),'last_closed_controller_unix':last_controller,'last_closed_controller_at':utc(last_controller),
                    'endpoint_unix':endpoint,'recorded_attempt_to_endpoint_seconds':endpoint-first if first is not None else None,
                    'tracked_goal_wall':goal_wall,
                    'interpretation':'Elapsed wall interval from first recorded scheduler attempt through final controller shutdown, or this live snapshot. Includes idle time; excludes earlier infrastructure whose complete wall start was not recorded.',
                    'earlier_infrastructure_start_unknown':True},
            'shutdown_evidence':{'controller_lock_free':lock_free,'running_attempts':running,'reserved_cpu':reserved,'job_status_counts':jobs,'process_identity_audit':process_audit},
            'evidence_sha256':{'controller_events':hashlib.sha256(json.dumps(controllers,sort_keys=True).encode()).hexdigest(),
                               'attempt_measurements':hashlib.sha256(json.dumps(attempts,sort_keys=True).encode()).hexdigest(),
                               'pool_rows':hashlib.sha256(json.dumps(pools,sort_keys=True).encode()).hexdigest()},
            'measured_generation_cpu':time.process_time()-start}
    (root/'reports/final_resource_accounting.json').write_text(json.dumps(report,indent=2)+'\n')
    body=f'''# Resource accounting — {'final shutdown' if shutdown else 'live preliminary snapshot'}

As of {report['snapshot_at']}, the ledger has charged **{charged:.6f} CPU seconds ({charged/3600:.6f} CPU-hours)** and reserved another {reserved:.6f} seconds. The conservative committed amount is {committed:.6f} seconds against the {limit:.0f}-second budget. These figures are budget accounting, not actual measured consumption.

The {len(controllers)} closed controller sessions measured **{controller_cpu:.6f} CPU seconds ({controller_cpu/3600:.6f} CPU-hours)** across their own process time and reaped worker process trees. This includes failed workers within those sessions. The attempts separately report {attempt_cpu:.6f} CPU seconds; their worker time overlaps the reaped-child measurements and is **not added**. The supported aggregate measured-coverage lower bound is {report['measured_coverage_lower_bound_cpu']:.6f} seconds, taking the larger of these two coverage totals.

An exact whole-research aggregate CPU figure is unavailable. Infrastructure, imports, source tooling and some manual analysis were bounded by prepaid allowances without exhaustive process-tree timing. The JSON retains separately reported manual timings and their reservation identities, including estimates, without assuming they are mutually disjoint or adding them twice. The conservative committed ledger amount is the budget upper envelope used by this campaign; it must not be called measured CPU.

The recorded scheduler wall interval begins at {utc(first)} and ends at {utc(endpoint)}: {(endpoint-first) if first is not None else 0:.6f} seconds. It includes idle time and {'ends after the controller released its lock' if shutdown else 'is preliminary while the controller or work remains active'}. Earlier setup predates the first scheduler attempt, so this is not a fabricated exact whole-project start-to-finish duration.

Shutdown confirmed: **{shutdown}**. Controller lock free: {lock_free}; running attempts: {running}; queued jobs: {jobs.get('queued',0)}; reserved CPU: {reserved}. Final publication must regenerate this report after shutdown if it is still preliminary. No geometric checks or optimization run during this accounting audit.
'''
    if goal_wall:
        body+=f"\nThe separate goal-service lifecycle starts at {goal_wall['created_at_utc']}, giving a tracked-goal elapsed span of {goal_wall['elapsed_to_endpoint_seconds']:.6f} seconds to the same endpoint. Its exact saved evidence hash is recorded in the JSON. Goal creation predates the first recorded scheduler attempt but is not asserted to be the first tool activity; pre-goal/bootstrap time remains unobserved.\n"
    (root/'reports/final_resource_accounting.md').write_text(body)
    return report


if __name__=='__main__':
    started=time.process_time()
    parser=argparse.ArgumentParser();parser.add_argument('--final',action='store_true');args=parser.parse_args()
    report=build(final=args.final)
    from .. import budget
    db=budget.connect('results/queue.sqlite3')
    with budget.transaction(db):db.execute('INSERT INTO events VALUES (?,?,?)',(time.time(),'final_reporting_subcost',json.dumps({'share':'verifier','purpose':'Resource-accounting metadata and process-identity audit','measured_process_cpu':time.process_time()-started,'allowance':'final_reporting_allowance','additional_charged_cpu':0})))
    print(json.dumps({k:report[k] for k in ('shutdown_confirmed','conservative_charged_cpu','conservative_committed_cpu','closed_controller_process_tree_cpu','measured_coverage_lower_bound_cpu','measured_generation_cpu')}))
