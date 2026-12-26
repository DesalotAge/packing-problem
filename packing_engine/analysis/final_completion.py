"""Seal completed report metadata after the final audits, without optimization."""
from pathlib import Path
import csv,hashlib,json,os,time


def main():
    started=time.process_time();root=Path('.');read=lambda p:json.loads((root/p).read_text())
    sha=lambda p:hashlib.sha256((root/p).read_bytes()).hexdigest()
    audit=read('reports/final_table_and_links_audit.json');resources=read('reports/final_resource_accounting.json')
    inventory=read('reports/final_certificate_inventory.json');index=read('reports/final_verified_records.json')
    novelty=read('reports/final_novelty_assessment.json');analysis=read('reports/final_results_analysis.json')
    directive=read('results/final_checkpoint_directive.json');goal=read('reports/goal_lifecycle_snapshot.json')
    assert not audit['issues'] and not audit['warnings'] and not inventory['issues']
    assert resources['shutdown_confirmed'] and directive['shutdown_confirmed'] and directive['no_new_optimization_authorized']
    assert time.time()-resources['snapshot_unix']<600,'OS audit is not recent enough'
    assert analysis['complete_round2'] and not analysis['unmapped_attempts']
    assert sha('FINAL_RESULTS.csv')==audit['csv_sha256']
    assert sha('reports/final_certificate_inventory.json')==audit['inventory_sha256']==index['inventory_sha256']
    assert sha('reports/final_novelty_assessment.json')==index['novelty_assessment_sha256']
    for path,digest in audit['report_hashes'].items():assert sha(path)==digest,('Report changed since final audit',path)
    assert index['distinct_instance_count']==inventory['counts']['current_record_instances']==novelty['active_distinct_record_instances']==41
    assert len(inventory['historical_round1_records'])==33 and len({r['canonical_id'] for r in inventory['historical_round1_records']})==33
    rows=list(csv.DictReader((root/'FINAL_RESULTS.csv').open()));assert len(rows)==871 and len({r['instance_id'] for r in rows})==871
    current=[r for r in rows if r.get('current_source_audited_record')=='True'];assert len(current)==41
    assert all(r['final_certified_witness_source_audited']=='True' for r in current)
    from .. import budget
    db=budget.connect('results/queue.sqlite3')
    assert db.execute("SELECT count(*) FROM jobs WHERE status IN ('queued','running')").fetchone()[0]==0
    assert db.execute('SELECT sum(reserved) FROM pools').fetchone()[0]==0
    assert db.execute("SELECT count(*) FROM jobs WHERE kind='search' AND round=2 AND status='completed'").fetchone()[0]==150
    assert db.execute("SELECT count(*) FROM jobs WHERE kind='search' AND round>2").fetchone()[0]==0
    completed=time.time();controller_end=resources['wall']['last_closed_controller_unix'];created=goal['created_at_unix']
    paths=['FINAL_RESEARCH_REPORT.md','FINAL_RESULTS.csv','METHODS_AND_EXPERIMENTS.md','PUBLICATION_CANDIDATES.md','README.md',
           'reports/final_certificate_inventory.json','reports/final_verified_records.json','reports/final_novelty_assessment.json',
           'reports/final_table_and_links_audit.json','reports/final_resource_accounting.json','results/final_shutdown_receipt.json']
    receipt={'reports_complete':True,'report_completion_unix':completed,'shutdown_confirmed':True,
             'scope':'Final metadata, exact identity, source-classification and link audits only. Existing geometry proofs were not rerun.',
             'counts':{'benchmarked_instances':598,'formula_only_instances':273,'csv_rows':871,'historical_round1_instances':33,
                       'current_source_audited_instances':41,'round2_new_instances':8,'round1_instances_further_improved':14,'round1_instances_not_further_improved':19},
             'outcomes':analysis['outcomes'],'new_infinite_family_established':False,'global_optimality_claimed':False,
             'cpu':{'closed_controller_process_tree_seconds':resources['closed_controller_process_tree_cpu'],
                    'conservative_charged_seconds':resources['conservative_charged_cpu'],'actual_whole_project_cpu_exact':None,
                    'note':'Final metadata/archival work is covered by prepaid reporting allowance; it is not included in closed-controller time. Separate overlapping attempt CPU is not added.'},
             'wall':{'tracked_goal_created_unix':created,'controller_shutdown_unix':controller_end,'report_completion_unix':completed,
                     'tracked_goal_to_report_completion_seconds':completed-created,
                     'controller_shutdown_to_report_completion_seconds':completed-controller_end,
                     'first_tool_to_report_completion_seconds':None,
                     'note':'Goal service creation is a tracked mission boundary, not the first tool invocation. Earlier bootstrap start is unknown. Archival backup/manifest follows report completion.'},
             'local_link_issues':0,'metadata_warnings':0,'source_context_link_exceptions':len(audit.get('source_context_link_exceptions',[])),
             'hash_verified_historical_link_context_exceptions':len(audit.get('historical_report_context_link_exceptions',[])),
             'artifact_sha256':{p:sha(p) for p in paths},'initial_directive_preserved':'results/final_checkpoint_directive.initial.json'}
    receipt_path=root/'results/final_completion_receipt.json';assert not receipt_path.exists(),'Completion receipt already exists; preserve it rather than overwrite'
    receipt_path.write_text(json.dumps(receipt,indent=2)+'\n')
    directive.update(reports_complete=True,report_completion_unix=completed,completion_receipt=str(receipt_path),completion_receipt_sha256=sha(str(receipt_path)))
    path=root/'results/final_checkpoint_directive.json';temporary=path.with_suffix('.tmp');temporary.write_text(json.dumps(directive,indent=2,sort_keys=True)+'\n');os.replace(temporary,path)
    cpu=time.process_time()-started
    with budget.transaction(db):
        db.execute('INSERT INTO events VALUES(?,?,?)',(time.time(),'final_reports_complete',json.dumps({'receipt':str(receipt_path),'sha256':sha(str(receipt_path)),'no_geometry_rechecks':True})))
        db.execute('INSERT INTO events VALUES(?,?,?)',(time.time(),'final_reporting_subcost',json.dumps({'share':'verifier','purpose':'Final completion receipt after identity/link/OS audits','measured_process_cpu':cpu,'allowance':'final_reporting_allowance','additional_charged_cpu':0})))
    used=sum(json.loads(r[0]).get('measured_process_cpu',0) for r in db.execute("SELECT payload FROM events WHERE type='final_reporting_subcost'") if json.loads(r[0]).get('share')=='verifier')
    print(json.dumps({'receipt':str(receipt_path),'counts':receipt['counts'],'wall':receipt['wall'],'measured_cpu':cpu,'verifier_reporting_share_used':used}))


if __name__=='__main__':main()
