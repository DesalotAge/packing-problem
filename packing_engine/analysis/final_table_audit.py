"""Cheap CSV identities, metadata arithmetic, and local report-link checks."""
from pathlib import Path
from fractions import Fraction as F
import csv,hashlib,json,re,time


def build(root=Path('.')):
    root=Path(root);started=time.process_time();issues=[];warnings=[];source_context=[];historical_context=[];checked_links=0
    inventory=json.loads((root/'reports/final_certificate_inventory.json').read_text())
    rows=list(csv.DictReader((root/'FINAL_RESULTS.csv').open()));byid={r['instance_id']:r for r in rows}
    catalog={x['id']:x for x in map(json.loads,(root/'catalog/instances.jsonl').read_text().splitlines())}
    if len(byid)!=len(rows):issues.append({'kind':'duplicate_csv_instance_ids'})
    benchmarked={r['instance_id'] for r in rows if r['scope']=='benchmarked computational instance'}
    if benchmarked!=set(catalog):issues.append({'kind':'benchmark_coverage_mismatch','missing':sorted(set(catalog)-benchmarked),'extra':sorted(benchmarked-set(catalog))})
    historical={r['canonical_id']:r for r in inventory['historical_round1_records']}
    witnesses=inventory['witnesses']
    path_fields=('round1_coordinates','round2_coordinates','best_numerical_coordinates','certified_coordinates','certificates','historical_round1_dossier','best_certified_dossier','canonical_definition','attempts_and_seeds','reproduction','implementation')
    for row in rows:
        ident=row['instance_id']
        if ident in historical and F(row['round1_historical_record_exact'])!=F(historical[ident]['exact_objective']):issues.append({'kind':'historical_round1_bound_changed','id':ident})
        if row.get('final_certified_bound_exact'):
            matches=[r for r in witnesses if r['canonical_id']==ident and r['exact_objective'] and F(r['exact_objective'])==F(row['final_certified_bound_exact'])]
            if not any(r['proof_valid'] and r['canonical_binding_valid'] and r['canonical_hash_binding_valid'] and r['proof_identity_hashes_match'] for r in matches):issues.append({'kind':'certified_csv_bound_without_bound_inventory_proof','id':ident})
            if row.get('current_source_audited_record')=='True' and not any(r['current_A'] for r in matches):
                if 'final_certified_witness_source_audited' not in row and 'final_certified_witness_category' not in row:
                    warnings.append({'kind':'instance_has_old_A_but_selected_bound_has_no_A_assessment','id':ident,'folder':row['best_certified_dossier']})
            endpoint=F(row['comparison_interval_lower' if row['objective_sense']=='minimize' else 'comparison_interval_upper'])
            expected=(endpoint-F(row['final_certified_bound_exact']))*(1 if row['objective_sense']=='minimize' else -1)
            if F(row['absolute_improvement_vs_comparison_exact'])!=expected:issues.append({'kind':'comparison_arithmetic_mismatch','id':ident})
        for field in path_fields:
            for link in filter(None,row.get(field,'').split(';')):
                if '://' in link:continue
                p,_,fragment=link.partition('#');target=root/p;checked_links+=1
                if not target.exists():issues.append({'kind':'missing_csv_artifact','id':ident,'field':field,'path':link});continue
                if fragment:
                    try:
                        value=json.loads(target.read_text())
                        for key in fragment.lstrip('/').split('/'):value=value[key]
                    except (ValueError,KeyError,TypeError):issues.append({'kind':'invalid_json_pointer','id':ident,'field':field,'path':link})
    report_files=[p for p in list(root.glob('*.md'))+list((root/'reports').rglob('*.md')) if p.name!='final_table_and_links_audit.md']
    source_manifest=json.loads((root/'reports/lai-source-audit/source_manifest.json').read_text())
    original_readme=next(s for s in source_manifest['sources'] if s['path']=='reports/lai-source-audit/README.md')
    source_unchanged=hashlib.sha256((root/original_readme['path']).read_bytes()).hexdigest()==original_readme['sha256']
    for path in report_files:
        for m in re.finditer(r'(?<!!)\[[^\]]+\]\(([^\s\)]+)(?:\s+[^\)]*)?\)',path.read_text()):
            target=m.group(1).strip('<>')
            if ':' in target.split('/')[0] or target.startswith('#'):continue
            target=target.split('#')[0]
            if not target:continue
            checked_links+=1
            if not (path.parent/target).exists():
                row={'kind':'broken_report_link','report':str(path.relative_to(root)),'target':target}
                if source_unchanged and str(path.relative_to(root))==original_readme['path']:
                    source_context.append({**row,'kind':'unaltered_author_snapshot_repository_relative_link','source_sha256':original_readme['sha256'],'upstream_context':source_manifest['repository']+'/tree/main/'+target,'upstream_link_not_revalidated':True})
                else:
                    archived=re.fullmatch(r'(.+)-([0-9a-f]{64})\.md',path.name) if path.parent==root/'reports/history' else None
                    original_parent=root/'reports'
                    if (archived and hashlib.sha256(path.read_bytes()).hexdigest()==archived[2]
                            and (original_parent/(archived[1]+'.md')).exists() and (original_parent/target).exists()):
                        historical_context.append({**row,'kind':'hash_verified_historical_report_relocation','historical_file_sha256':archived[2],
                                                   'original_logical_path':'reports/'+archived[1]+'.md','original_link_base':'reports/',
                                                   'resolved_original_context_target':str((original_parent/target).resolve().relative_to(root.resolve())),
                                                   'historical_bytes_modified':False,'note':'Original link base is retained as archival metadata. Existence at that logical location is checked; current target bytes are not asserted to be the earlier historical snapshot.'})
                    else:issues.append(row)
    result={'scope':'Metadata only: every CSV artifact path, exact bound comparisons, original Round1 identities and local Markdown link targets. No geometric proofs rerun; Markdown anchor semantics and remote URLs are not revalidated.',
            'csv_rows':len(rows),'benchmarked_rows':len(benchmarked),'formula_only_rows':len(rows)-len(benchmarked),'historical_round1_records':len(historical),
            'current_source_audited_record_rows':sum(r.get('current_source_audited_record')=='True' for r in rows),
            'report_markdown_files':len(report_files),'checked_local_links':checked_links,'issues':issues,'warnings':warnings,'source_context_link_exceptions':source_context,'historical_report_context_link_exceptions':historical_context,
            'csv_sha256':hashlib.sha256((root/'FINAL_RESULTS.csv').read_bytes()).hexdigest(),
            'inventory_sha256':hashlib.sha256((root/'reports/final_certificate_inventory.json').read_bytes()).hexdigest(),
            'report_hashes':{str(p.relative_to(root)):hashlib.sha256(p.read_bytes()).hexdigest() for p in report_files},
            'measured_process_cpu':time.process_time()-started}
    (root/'reports/final_table_and_links_audit.json').write_text(json.dumps(result,indent=2)+'\n')
    (root/'reports/final_table_and_links_audit.md').write_text(f"# Final table and links audit\n\n{result['scope']}\n\nChecked {len(rows)} unique CSV rows ({len(benchmarked)} benchmarked and {len(rows)-len(benchmarked)} formula-only), preserved {len(historical)} original Round1 record bounds, and checked {checked_links} local artifact/link targets across {len(report_files)} report Markdown files and the CSV.\n\nExceptions: {len(issues)}. Warnings: {len(warnings)}. Separately documented source-context links: {len(source_context)}, all from the unchanged, SHA-bound author README snapshot; their upstream repository paths are retained and were not silently rewritten or represented as locally downloaded files. Separately documented historical relocation links: {len(historical_context)}, whose archived filename hashes match their unchanged bytes and whose original reports/ link base is recorded explicitly. Ordinary current project/report links remain strict. The JSON lists every exception and binds this audit to the exact CSV, inventory and report bytes, excluding this generated audit note itself. Changes after those hashes require a fresh metadata audit.\n")
    return result


if __name__=='__main__':
    started=time.process_time();r=build()
    from .. import budget
    db=budget.connect('results/queue.sqlite3')
    with budget.transaction(db):db.execute('INSERT INTO events VALUES (?,?,?)',(time.time(),'final_reporting_subcost',json.dumps({'share':'verifier','purpose':'CSV and report-link metadata audit','measured_process_cpu':time.process_time()-started,'allowance':'final_reporting_allowance','additional_charged_cpu':0})))
    print(json.dumps({k:r[k] for k in ('csv_rows','benchmarked_rows','historical_round1_records','checked_local_links','issues','warnings','measured_process_cpu')}))
