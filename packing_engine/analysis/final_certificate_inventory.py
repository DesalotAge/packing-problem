"""Metadata-only final certificate inventory; never reruns geometric proofs."""
from pathlib import Path
from fractions import Fraction as F
import collections,datetime,hashlib,json,time


def export_final_index(report,root=Path('.')):
    """Publish a separate final index; never rewrite interim/historical indices."""
    root=Path(root);novelty_path=root/'reports/final_novelty_assessment.json'
    novelty=json.loads(novelty_path.read_text());records=[]
    for row in sorted((r for r in report['witnesses'] if r['current_A']),key=lambda r:(r['family'],r['n'])):
        ident=row['canonical_id'];n=novelty['records_by_id'][ident]
        assert n['witness_sha256']==row['witness_sha256'],('Final novelty snapshot is stale',ident)
        value=F(row['exact_objective']);assert value==F(n.get('exact_objective') or n['objective_exact'])
        interval=n.get('comparison_interval') or n['strongest_benchmark_interval'];sense=row['objective_sense']
        threshold=F(interval['lower' if sense=='minimize' else 'upper'])
        assert value<threshold if sense=='minimize' else value>threshold
        readable=None
        for precision in range(12,41):
            scale=10**precision;scaled=value*scale
            q=-(-scaled.numerator//scaled.denominator) if sense=='minimize' else scaled.numerator//scaled.denominator
            rounded=F(q,scale)
            if (rounded<threshold if sense=='minimize' else rounded>threshold):
                readable=f'{q//scale}.{q%scale:0{precision}d}'.rstrip('0').rstrip('.');break
        if readable is None:readable=str(value)
        assert F(readable)>=value if sense=='minimize' else F(readable)<=value
        records.append({'canonical_id':ident,'n':row['n'],'family':row['family'],'objective_sense':sense,
                        'exact_objective':str(value),'outward_display_bound':readable,'comparison_interval':interval,
                        'witness_sha256':row['witness_sha256'],'folder':row['folder'],
                        'witness_paths':row['witness_paths'],'certificate_paths':row['certificate_paths'],
                        'novelty_classification':n.get('classification'),'priority_supported':n.get('priority_supported'),
                        'numerical_refinement_flag':n.get('refinement_flag'),'source_urls':n.get('source_urls',[]),
                        'source_snapshot_date':n.get('source_snapshot_date'),'historical_round1_record':ident in {r['canonical_id'] for r in report['historical_round1_records']}})
    result={'generated_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'records':records,
            'distinct_instance_count':len(records),'historical_round1_instance_count':len(report['historical_round1_records']),
            'scope':'Final source-audited feasible bounds. Exact certificates are retained evidence, not rerun here; final source inheritance is not a second geometry verification. No global optimality or new infinite-family theorem.',
            'inventory_sha256':hashlib.sha256((root/'reports/final_certificate_inventory.json').read_bytes()).hexdigest(),
            'novelty_assessment_sha256':hashlib.sha256(novelty_path.read_bytes()).hexdigest()}
    (root/'reports/final_verified_records.json').write_text(json.dumps(result,indent=2)+'\n')
    body='# Final verified-bound index\n\n'+result['scope']+'\n\n'+f"**{len(records)} distinct instances** are indexed; all **{len(report['historical_round1_records'])} original Round1 record identities** remain preserved in the [certificate inventory](final_certificate_inventory.md). Later witnesses replace a bound for counting purposes; they do not create additional instances. The original interim `verified_records` files remain separate historical reporting artifacts.\n\n"
    body+='| Instance | Certified bound | Exact objective | Final novelty assessment | Evidence |\n|---|---:|---|---|---|\n'
    for r in records:
        relation='≤' if r['objective_sense']=='minimize' else '≥';folder=r['folder']
        leaf='README.md' if (root/folder/'README.md').exists() else 'witness.json'
        body+=f"| {r['canonical_id']} | {relation} {r['outward_display_bound']} | {r['exact_objective']} | {r['novelty_classification']} | [Dossier](../{folder}/{leaf}) |\n"
    body+='\nAll displayed bounds are rounded in the supported direction and still beat the entire applicable source interval. Tiny improvements remain numerical refinements unless stronger structural evidence is supplied; the linked novelty assessment distinguishes that issue from exact admissibility. [FINAL_RESULTS.csv](../FINAL_RESULTS.csv) separates numerical and certified bounds, source priority, and historical/round-specific outcomes. No record count is inferred from a floating-point solver success flag.\n'
    (root/'reports/final_verified_records.md').write_text(body)
    return result


def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def build(root=Path('.')):
    start=time.process_time();root=Path(root);issues=[]
    catalogue={x['id']:x for x in map(json.loads,(root/'catalog/instances.jsonl').read_text().splitlines())}
    objects={};witnesses={};certificates=[];instances={};assessments=[]
    for path in sorted((root/'results').rglob('*.json')):
        if not (any(s in path.name for s in ('witness','certificate','instance','assessment')) or any(s in path.parts for s in ('pilots','diagram_seeds','structural','fallback_witnesses'))):continue
        try:value=json.loads(path.read_text())
        except (ValueError,OSError):continue
        if not isinstance(value,dict):continue
        relative=str(path.relative_to(root));objects[relative]=value
        if 'objects' in value and 'container' in value and 'family' in value:
            witnesses.setdefault(digest(value),{'value':value,'paths':[]})['paths'].append(relative)
        embedded=value.get('witness')
        if isinstance(embedded,dict) and 'objects' in embedded and 'container' in embedded:
            group=witnesses.setdefault(digest(embedded),{'value':embedded,'paths':[]})
            group['paths'].append(relative+'#/witness')
            if value.get('instance_id') in catalogue:group.setdefault('canonical_ids',set()).add(value['instance_id'])
        if value.get('valid') is True and isinstance(value.get('witness_sha256'),str) and ('checks' in value or 'pair_checks' in value):
            certificates.append((relative,value))
        if 'family' in value and 'objective' in value and 'n' in value and 'objects' not in value:
            instances.setdefault(digest(value),[]).append(relative)
        if 'category' in value and 'instance_id' in value and 'witness_sha256' in value:
            assessments.append((relative,value))
    cert_by=collections.defaultdict(list);assess_by=collections.defaultdict(list)
    for p,c in certificates:cert_by[c['witness_sha256']].append((p,c))
    for p,a in assessments:assess_by[a['witness_sha256']].append((p,a))
    # Preserve canonical payloads embedded in immutable experiments as evidence too.
    for path in (root/'results').rglob('*experiment.json'):
        try:value=json.loads(path.read_text());payload=value.get('job',{}).get('instance')
        except (ValueError,OSError,AttributeError):continue
        if isinstance(payload,dict):instances.setdefault(digest(payload),[]).append(str(path.relative_to(root))+'#/job/instance')
    rows=[]
    for whash,proofs in sorted(cert_by.items()):
        if whash not in witnesses:
            issues.append({'kind':'valid_certificate_without_located_witness','witness_sha256':whash,'certificate_paths':[p for p,c in proofs]});continue
        w=witnesses[whash]['value'];paths=witnesses[whash]['paths'];aa=assess_by[whash]
        current=[(p,a) for p,a in aa if Path(p).name=='assessment.json']
        ids={a['instance_id'] for p,a in aa if a['instance_id'] in catalogue}
        ids.update(c['instance_id'] for p,c in proofs if c.get('instance_id') in catalogue)
        ids.update(witnesses[whash].get('canonical_ids',set()))
        if not ids:
            if w['family']=='circles_in_circle':ids.add('cci-'+str(w['n']))
            elif w['family']=='circles_in_square':ids.add('csq-'+str(w['n']))
            elif w['family']=='heterogeneous_circles_in_square':ids.add('csqn-'+str(w['n']))
        canonical_id=next(iter(ids)) if len(ids)==1 else None
        row_issues=[]
        if len(ids)!=1:row_issues.append({'kind':'canonical_id_unresolved_or_ambiguous','candidate_ids':sorted(ids)})
        objectives={str(F(c.get('objective',c.get('objective_exact')))) for p,c in proofs if c.get('objective',c.get('objective_exact')) is not None}
        if len(objectives)!=1:row_issues.append({'kind':'objective_metadata_disagreement','values':sorted(objectives)})
        active=[(p,a) for p,a in current if a['category']=='A']
        preferred=(active or current or aa)
        folder=str(Path(preferred[0][0]).parent) if preferred else str(Path(paths[0]).parent)
        text=folder
        if 'isolated-replay' in text or 'isolated_replays' in text:stage='isolated_replay';round_number=None
        elif 'round-2' in text:stage='round2';round_number=2
        elif '/pilots/' in text or 'lp-backtracking' in text:stage='pilot';round_number=None
        elif 'reproduction' in text:stage='reproduction';round_number=None
        elif 'round-1' in text or (canonical_id and Path(folder).name==canonical_id+'-exact-contraction'):
            stage='round1';round_number=1
        else:stage='other';round_number=None
        primary=[(p,c) for p,c in proofs if c.get('canonical_binding_valid')]
        canonical_paths=[];missing=[]
        for p,c in primary:
            h=c.get('instance_sha256',c.get('canonical_instance_sha256'))
            if h is None:continue # Independent dimension check can bind radii directly without asserting a payload digest.
            if h in instances:canonical_paths.extend(instances[h])
            else:missing.append({'certificate_path':p,'declared_instance_sha256':h})
        canonical_ok=bool(canonical_paths) and not missing
        if missing:row_issues.append({'kind':'canonical_payload_not_located_for_some_certificate_copies','details':missing})
        audit_paths=[];history=[];eligible_active=[];assessment_bindings=[]
        for p,a in aa:
            folder_a=root/Path(p).parent;ap=folder_a/'novelty_audit.json'
            if ap.exists():audit_paths.append(str(ap.relative_to(root)))
            history.append({'path':p,'category':a['category'],'historical_category':a.get('historical_category'),
                            'novelty_verified':bool(a.get('novelty_verified')),'superseded_by':a.get('superseded_by'),
                            'source_audit_path':a.get('source_audit_path'),'source_audit_sha256':a.get('source_audit_sha256')})
            if a.get('source_audit_sha256') and a.get('source_audit_path'):
                target=root/a['source_audit_path']
                if not target.exists() or hashlib.sha256(target.read_bytes()).hexdigest()!=a['source_audit_sha256']:
                    row_issues.append({'kind':'assessment_source_audit_hash_not_current','assessment_path':p,'target':a['source_audit_path']})
            if Path(p).name=='assessment.json' and a['category']=='A':
                target=root/a.get('source_audit_path','__missing_source_audit__')
                source_bound=target.is_file() and hashlib.sha256(target.read_bytes()).hexdigest()==a.get('source_audit_sha256')
                objective_bound=bool(len(objectives)==1 and a.get('certified_objective') is not None and F(a['certified_objective'])==F(next(iter(objectives))))
                eligible=bool(a.get('valid') and a.get('novelty_verified') and a.get('canonical_binding_valid',True) and source_bound and objective_bound)
                assessment_bindings.append({'assessment_path':p,'exact_objective_matches':objective_bound,'source_audit_hash_matches':source_bound,'eligible_source_audited_assessment':eligible})
                if eligible:eligible_active.append((p,a))
                else:row_issues.append({'kind':'stored_A_assessment_binding_failed','assessment_path':p})
        original_circle=bool(canonical_id and any(Path(p).parent.name==canonical_id+'-exact-contraction' and Path(p).name=='witness.json' for p in paths))
        original_square=bool(canonical_id and canonical_id.startswith(('csq-','csqn-')) and any(a.get('category')=='A' or a.get('historical_category')=='A' for p,a in aa) and stage=='round1')
        r1=(original_circle or original_square) and any(a.get('category')=='A' or a.get('historical_category')=='A' for p,a in aa)
        category='A' if active else (current[0][1]['category'] if current else 'unassessed')
        row={'canonical_id':canonical_id,'family':w['family'],'n':w['n'],'witness_sha256':whash,
             'exact_objective':next(iter(objectives)) if len(objectives)==1 else None,
             'objective_sense':catalogue.get(canonical_id,{}).get('objective'),'source_round':round_number,'provenance_stage':stage,
             'historical_r1_33':bool(r1),'folder':folder,'folders':sorted(set(str(Path(p).parent) for p in paths)),
             'witness_paths':paths,'certificate_paths':[p for p,c in proofs],'canonical_instance_paths':sorted(set(canonical_paths)),
             'assessment_paths':[p for p,a in aa],'source_audit_paths':sorted(set(audit_paths)),
             'proof_valid':True,'canonical_binding_valid':bool(primary),'proof_identity_hashes_match':True,
             'canonical_hash_binding_valid':canonical_ok,'current_category':category,'current_A':bool(eligible_active),
             'stored_A_assessment_present':bool(active),
             'novelty_verified':bool(eligible_active),'source_assessment_bindings':assessment_bindings,
             'assessment_history':history,'proof_metadata':[{'path':p,'checker':c.get('checker',c.get('implementation')),'checks':c.get('checks'),'pair_checks':c.get('pair_checks'),'instance_sha256':c.get('instance_sha256',c.get('canonical_instance_sha256'))} for p,c in proofs],
             'issues':row_issues}
        rows.append(row)
    for p,a in assessments:
        if Path(p).name=='assessment.json' and a['category']=='A' and (a['witness_sha256'] not in cert_by or a['witness_sha256'] not in witnesses):
            issues.append({'kind':'stored_A_without_matching_valid_certificate_and_witness','assessment_path':p})
    # Final dossiers can strengthen a record without editing the historical A
    # assessment. Keep that source evidence, but count only one current bound.
    selected={}
    for row in rows:
        if not row['current_A']:continue
        ident=row['canonical_id'];old=selected.get(ident)
        if not row['exact_objective'] or not row['canonical_hash_binding_valid']:
            issues.append({'kind':'stored_A_without_bound_canonical_payload','canonical_id':ident,'witness_sha256':row['witness_sha256']});continue
        value=F(row['exact_objective'])
        if old is None or (value<F(old['exact_objective']) if row['objective_sense']=='minimize' else value>F(old['exact_objective'])):
            selected[ident]=row
    for row in rows:
        row['current_A']=selected.get(row['canonical_id']) is row
        row['record_selection_status']=('strongest_source_audited_witness' if row['current_A'] else
                                        'preserved_source_audited_witness' if row['stored_A_assessment_present'] else
                                        'other_certified_witness')
    r1=[]
    for row in rows:
        if not row['historical_r1_33']:continue
        later=[{'witness_sha256':q['witness_sha256'],'folder':q['folder'],'exact_objective':q['exact_objective'],'stage':q['provenance_stage'],'current_A':q['current_A']} for q in rows if q['canonical_id']==row['canonical_id'] and q['exact_objective'] and F(q['exact_objective'])<F(row['exact_objective'])]
        r1.append({'canonical_id':row['canonical_id'],'folder':row['folder'],'witness_sha256':row['witness_sha256'],'exact_objective':row['exact_objective'],'current_category':row['current_category'],'later_stronger_witnesses':later})
    if len(r1)!=33 or len({r['canonical_id'] for r in r1})!=33:issues.append({'kind':'historical_round1_count_not_33','count':len(r1)})
    current_records=[{'canonical_id':r['canonical_id'],'folder':r['folder'],'exact_objective':r['exact_objective'],'witness_sha256':r['witness_sha256']} for r in rows if r['current_A']]
    if len(current_records)!=len({r['canonical_id'] for r in current_records}):issues.append({'kind':'duplicate_current_A_instance'})
    report={'schema_version':'final-certificate-inventory-v1.1','generated_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
            'scope':'All located valid certificate metadata and matching exact witness JSONs under results/. Includes historical, pilot, reproduction and repeated artifact copies, deduplicated by witness hash. No geometry or source proof rerun. Independent standalone source-coordinate files without a stored valid certificate are outside this inventory.',
            'witnesses':rows,'historical_round1_records':sorted(r1,key=lambda r:r['canonical_id']),
            'current_record_instances':sorted(current_records,key=lambda r:r['canonical_id']),'issues':issues,
            'counts':{'unique_certified_witnesses':len(rows),'valid_certificate_artifacts':len(certificates),'historical_round1_records':len(r1),'current_record_instances':len(current_records),'witnesses_with_metadata_issues':sum(bool(r['issues']) for r in rows)},
            'cpu':{'measured_process_cpu':time.process_time()-start,'allowance':'final_reporting_allowance/verifier','no_additional_charge':True}}
    (root/'reports/final_certificate_inventory.json').write_text(json.dumps(report,indent=2)+'\n')
    body='# Final certificate inventory — metadata audit\n\n'+report['scope']+'\n\n'+f"Located **{len(rows)} distinct certified witnesses**, represented by {len(certificates)} valid certificate artifacts. Preserved **{len(r1)} original Round1 record identities** and **{len(current_records)} current distinct record instances**. Duplicate witness copies are not new results. A stored valid certificate is historical proof evidence; this inventory only checks hashes and metadata.\n\n"
    body+='## Preserved Round1 records\n\n| Instance | Original exact bound | Original dossier | Later stronger witness count |\n|---|---|---|---:|\n'
    for r in sorted(r1,key=lambda r:r['canonical_id']):body+=f"| {r['canonical_id']} | {r['exact_objective']} | [{Path(r['folder']).name}](../{r['folder']}/witness.json) | {len(r['later_stronger_witnesses'])} |\n"
    body+='\n## Metadata limitations and exceptions\n\n'
    body+='The JSON inventory retains every certificate path, exact witness hash, canonical payload path, source-audit path and historical assessment. `canonical_binding_valid` records that a primary certificate asserted canonical binding; `canonical_hash_binding_valid` additionally requires the corresponding payload bytes to be located and their canonical digest to match. Original A assessment bytes are preserved: `stored_A_assessment_present` records that history, whereas `current_A` selects only the strongest source-audited bound per instance. Historical source-audit pointers can become stale when a raw source audit is refreshed; copied immutable evidence in a later dossier remains separately listed. Missing payloads or stale audit pointers are reported rather than treated as new geometry failures.\n\n'
    body+=f"Top-level inventory exceptions: {len(issues)}. Witness rows with metadata exceptions: {report['counts']['witnesses_with_metadata_issues']}. See the machine-readable `issues` arrays for paths and exact details. No exception is silently promoted into a new certificate.\n"
    (root/'reports/final_certificate_inventory.md').write_text(body)
    return report


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser();parser.add_argument('--final-index',action='store_true');parser.add_argument('--index-only',action='store_true',help='Rebind final index to stable inventory and updated final novelty prose without rescanning witnesses');args=parser.parse_args()
    started=time.process_time();report=json.loads(Path('reports/final_certificate_inventory.json').read_text()) if args.index_only else build()
    if args.final_index or args.index_only:export_final_index(report)
    from .. import budget
    db=budget.connect('results/queue.sqlite3')
    with budget.transaction(db):db.execute('INSERT INTO events VALUES (?,?,?)',(time.time(),'final_reporting_subcost',json.dumps({'share':'verifier','purpose':'Historical certificate inventory metadata refresh','measured_process_cpu':time.process_time()-started,'allowance':'final_reporting_allowance','additional_charged_cpu':0})))
    print(json.dumps({'counts':report['counts'],'issues':report['issues'],'cpu':report['cpu']}))
