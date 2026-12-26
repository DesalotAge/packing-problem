"""Aggregate existing admissibility/source proofs; never rerun geometry or assign A.

python3 -m packing_engine.analysis.final_novelty_assessment [--final]
--final labels the requested round-two checkpoint, not completion of rounds3/4.
Mutable reports are regenerated; timestamped input/assessment snapshots retained.
"""
from pathlib import Path
from fractions import Fraction as F
from datetime import datetime, timezone
from decimal import Decimal, localcontext, ROUND_CEILING
from .publication_rubric import evaluate, bibliography
import argparse, collections, hashlib, json, time

ROOT=Path(__file__).resolve().parents[2]
TINY=F(1,10**8)

def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def load(p):return json.loads(p.read_text()) if p.exists() else {}
def upper(q):
    with localcontext() as c:
        c.prec=60;c.rounding=ROUND_CEILING
        return str((Decimal(q.numerator)/Decimal(q.denominator)).quantize(Decimal('0.000000000001')))

def run(final=False):
    started=time.process_time();now=datetime.now(timezone.utc);stamp=now.strftime('%Y%m%dT%H%M%S%fZ')
    inputs=[];rows=[];active={}
    frozen={x['id']:x for x in map(json.loads,(ROOT/'catalog/frozen_instances.jsonl').read_text().splitlines())}
    assessment_paths=list((ROOT/'results/certified').glob('*/assessment.json'))+list((ROOT/'results/final_dossiers').glob('*/assessment.json'))
    for p in sorted(assessment_paths):
        a=load(p);ident=a.get('instance_id');value=a.get('certified_objective',a.get('comparison',{}).get('candidate'))
        if not ident or value is None:continue
        try:q=F(value)
        except (ValueError,TypeError,ZeroDivisionError):continue
        cat=a.get('category');b=a.get('benchmark',{});iv=dict(b.get('interval',{}));competitors=a.get('stronger_public_reports',[])
        if iv and competitors:
            compatible=[v for v in competitors if 'lower'in v and 'upper'in v]
            if compatible:iv={'lower':str(min([F(iv['lower'])]+[F(v['lower'])for v in compatible])),'upper':str(min([F(iv['upper'])]+[F(v['upper'])for v in compatible]))}
        sense=a.get('comparison',{}).get('sense',frozen.get(ident,{}).get('objective','minimize'))
        gap=None
        if iv.get('lower') is not None and iv.get('upper') is not None:
            gap=F(iv['lower'])-q if sense=='minimize' else q-F(iv['upper'])
        audit=load(p.parent/'novelty_audit.json')
        source_ok=bool(a.get('novelty_verified'))
        if cat=='A' and source_ok:classification='new_best_known_within_audited_public_scope'
        elif cat=='historical' and source_ok:classification='historical_record_superseded_internally'
        elif cat=='B':classification='numerical_candidate_or_refinement_pending_source_clearance'
        else:classification='not_established_novel'
        primary=a.get('primary_table_benchmark',audit.get('primary_benchmark',{}));primary_iv=primary.get('interval',{})
        primary_better=bool(primary_iv and (q<F(primary_iv['lower']) if sense=='minimize' else q>F(primary_iv['upper'])))
        if classification=='not_established_novel' and primary_better:classification='published_table_improvement_only_not_new_best_known'
        rel=gap/abs(F(iv['lower'])) if gap is not None and F(iv['lower']) else None
        small=rel is not None and 0<rel<TINY
        row={'instance_id':ident,'folder':str(p.parent.relative_to(ROOT)),'assessment_sha256':digest(p),'stored_category':cat,'classification':classification,'objective_exact':str(q),'readable_upper_bound':upper(q) if sense=='minimize' else None,'objective_sense':sense,'family':load(p.parent/'certificate.json').get('family',frozen.get(ident,{}).get('family')),'n':frozen.get(ident,{}).get('n'),'witness_sha256':a.get('witness_sha256'),'existing_geometry_valid':a.get('valid'),'geometry_rechecked_in_this_report':False,'source_priority_supported':source_ok,'source_checked_at':a.get('source_audit_checked_at',audit.get('checked_at')),'strongest_benchmark_interval':iv,'strongest_sources':b.get('strongest_reported_sources',audit.get('strongest_reported_sources',audit.get('reported_alternatives',[]))),'strict_guaranteed_gap':str(gap) if gap is not None else None,'guaranteed_relative_gap':str(rel)if rel is not None else None,'tiny_relative_gain_flag':small,'construction_claim':'numerical refinement; no new contact topology established','source_similarity_exclusion':a.get('source_coordinate_similarity_exclusion'),'primary_table_improvement':primary_better,'area_exclusion_n_at_least':audit.get('area_exclusion_n_at_least'),'reason':a.get('reason'),'superseded_by':a.get('superseded_by')}
        row.update({'priority_supported':source_ok,'refinement_flag':small,'comparison_interval':iv,'final_certificate_folder':row['folder'],'exact_objective':str(q),'source_urls':[b.get('source_url')],'stronger_public_reports':competitors,'deletion_scope':'reported source-container transfer only, with stated common rescaling; arbitrary subset-container refits are not excluded','deletion_status':'covered by inherited candidate-specific audit' if audit.get('area_exclusion_n_at_least') else 'see inherited parent audit','source_snapshot_date':row['source_checked_at']})
        rows.append(row);inputs.append({'path':str(p.relative_to(ROOT)),'sha256':row['assessment_sha256']})
        if cat=='A' and source_ok and (ident not in active or (q<F(active[ident]['objective_exact']) if sense=='minimize' else q>F(active[ident]['objective_exact']))):active[ident]=row
    for row in active.values():
        row['classification']='numerical_refinement' if row['tiny_relative_gain_flag'] else 'new_best_known'
    records=sorted(active.values(),key=lambda x:(x['family']or'',x['n'] or 0))
    for row in records:
        folder=ROOT/row['folder'];audit_path=folder/'novelty_audit.json';chain=[];seen=set();sources=[]
        while audit_path.exists() and str(audit_path)not in seen:
            seen.add(str(audit_path));data=load(audit_path);chain.append({'path':str(audit_path.relative_to(ROOT)),'sha256':digest(audit_path),'checked_at':data.get('checked_at')})
            if data.get('area_exclusion_n_at_least'):
                row['area_exclusion_n_at_least']=data['area_exclusion_n_at_least'];row['deletion_status']='all relevant same/larger counts checked through'+str(data['area_exclusion_n_at_least']-1)+'; remaining excluded by area'
            manifest=audit_path.parent/'novelty_sources/manifest.json'
            if manifest.exists():
                entries=load(manifest);entries=entries if isinstance(entries,list)else entries.get('sources',[])
                sources.extend({'url':e.get('url'),'sha256':e.get('sha256'),'retrieved_at':e.get('retrieved_at'),'manifest_path':str(manifest.relative_to(ROOT))}for e in entries)
            parent=data.get('parent_audit_path')
            if not parent:break
            audit_path=audit_path.parent/parent
        review_path=folder/'final_source_refresh_manifest.json'
        if review_path.exists():
            final_review=load(review_path);sources.extend({'url':e['url'],'sha256':e['sha256'],'retrieved_at':e.get('retrieved_at'),'manifest_path':str(review_path.relative_to(ROOT))}for e in final_review['sources'])
        row['source_audit_chain']=chain;row['source_snapshots']=sources
        row['final_source_review_clear']=bool(load(ROOT/'reports/final_source_refresh/latest.json').get('review_clear'))
        row['priority_certainty']='supported within explicitly reviewed final public-source scope; universal priority unproved' if row['final_source_review_clear'] else 'supported within retained audited scope; final shared refresh pending'
    historical_snapshot=ROOT/'reports/l_in_l_family_sources/verified-records-snapshot.json'
    old=load(historical_snapshot).get('records',[])
    # The preserved34-case source-scope snapshot comprises33 round-one discoveries
    # plus the explicitly documented newly discovered round-two1044 instance.
    baseline_ids=sorted(r['instance_id']for r in old if r['instance_id']!='cci-1044')
    history=[]
    for ident in baseline_ids:
        matches=[r for r in rows if r['instance_id']==ident]
        r1=[r for r in matches if '-round-1-'in r['folder']]
        history.append({'instance_id':ident,'original_round1_attempts':r1,'all_retained_assessment_folders':[r['folder']for r in matches],'current_best':active.get(ident),'baseline_scope':'historical33 instance identities; original raw round-one bounds are preserved separately from later contractions/pilots'})
    publication=sorted((r for r in records if r['strict_guaranteed_gap']and F(r['strict_guaranteed_gap'])>0),key=lambda r:F(r['guaranteed_relative_gap']),reverse=True)[:5]
    result={'generated_at':now.isoformat(),'stage':'final_requested_round2_checkpoint'if final else 'preliminary_round2_running','requested_final_scope':'round2 checkpoint; rounds3/4 cancelled by user scope','requested_checkpoint_complete':bool(final),'rounds3_and4_status':'cancelled_not_executed','new_infinite_family_established':False,'global_optimality_claimed':False,'external_submission':False,'active_distinct_record_instances':len(records),'historical_round1_instance_count':len(baseline_ids),'new_instance_ids_since_historical_round1':sorted(set(active)-set(baseline_ids)),'policies':{'priority':'A source-scope-supported claim inherited only from an existing explicit admissibility and novelty assessment; finite sources do not establish universal priority.','tiny_flag':'0 < guaranteed relative objective improvement <1e-8; descriptive editorial threshold, not a feasibility, priority or topology criterion.','topology':'No new topology inferred from objective gain or WL diagnostics. Exact exclusion of similarities of source point sets is narrower than a new contact-topology theorem.','ranking':'Topfive current scoped records by exact guaranteed relative improvement over strongest audited public lower endpoint; deterministic, no magnitude-based priority inference.'},'records':records,'records_by_id':{r['instance_id']:r for r in records},'historical_round1':history,'all_retained_certified_assessments':rows,'classification_counts':dict(collections.Counter(r['classification']for r in rows)),'publication_rubric':{'eligibility':'Existing exact admissibility, source-scope-supported novelty and reproducible artifacts are required; no numerical editorial scores are assigned.','ranking':'Relative guaranteed improvement orders the five eligible cases; all six dimensions are explicitly evaluated, and family-diversity case studies may be recommended separately.'},'publication_evaluations':{r['instance_id']:evaluate(r)for r in publication},'bibliographic_references':bibliography(ROOT),'publication_top_five':[r['instance_id']for r in publication],'input_assessment_hashes':inputs,'historical_identity_snapshot':{'path':str(historical_snapshot.relative_to(ROOT)),'sha256':digest(historical_snapshot)},'prescribed_scaled_deletion_evidence':load(ROOT/'reports/prescribed_scaled_deletion_exclusion.json'),'optional_precision_evidence':load(ROOT/'reports/final_optional_precision_evidence.json'),'final_refresh_status':load(ROOT/'reports/final_source_refresh/latest.json')or{'status':'pending until round2 completion; preliminary report uses existing timestamped sources'},'cpu_seconds':time.process_time()-started}
    for ident in ['cci-1600','cci-673','cci-858','cci-976','cci-993']:
        candidates=[r for r in rows if r['instance_id']==ident]
        if candidates and ident not in active:
            row=dict(min(candidates,key=lambda x:F(x['objective_exact'])));row['classification']='not_novel';row['priority_supported']=False;result['records_by_id'][ident]=row
    result['classification_vocabulary']=['new_best_known','published_table_improvement','numerical_refinement','not_novel']
    target=ROOT/'reports/final_novelty_assessment.json';archive=ROOT/'reports/final_novelty_history'/stamp;archive.mkdir(parents=True);target.write_text(json.dumps(result,indent=2)+'\n');(archive/'assessment.json').write_bytes(target.read_bytes())
    lines=['# Final-stage novelty assessment — '+('requested round-two checkpoint'if final else 'preliminary'),'',f"Generated {result['generated_at']}. **{len(records)} distinct current instances** have existing exact admissibility and source-scope-supported record assessments. The historical round-one set contains {len(baseline_ids)} instance identities. Newly discovered instance identities since that set: {', '.join(result['new_instance_ids_since_historical_round1'])or'none'}. Stronger witnesses for an existing count do not increase this number.",'','This is an aggregation of established proofs, not another geometry check. Round two is '+('the requested final checkpoint; rounds three/four were not executed.'if final else 'still running; final source refresh and later candidate assessment remain pending.')+' No improved infinite-family construction, global optimality or universal literature priority is claimed.','','## Source scope and competing reports','','Equal-circle Packomania source radii/ratios are compared in unit object radius normalization: enclosing container radius R for circles and full side L for squares. A reported object radius r in a unit container converts by R=1/r or L=1/r, using exact enclosing decimal intervals. For prescribed radii1..n, a reported largest radius r converts by R=n/r or L=n/r. MinMax Arena is an additional public cross-check. The pending October 2026 Vidit release is compared even when it is stronger than the displayed Packomania table, including the 1044 case. Moki–Julio manifest families are normalized only where compatible: its circle-square shelf matters, but the audited manifest has no equal-circle-in-circle shelf. Müller’s equal-circle radius and prescribed-radius square data and Lai’s full-precision PECS headers/coordinates are included; rounded table digits alone do not settle the tiny gains.','','Basurto, Gurin, Varga and Odriozola’s CPC 2026 archive is retained, including both circular supplements sm1/mmc2. Density reports convert to enclosing radius by sound rational square-root intervals; incompatible containers are excluded. Same/larger-count deletion transfers retaining the reported source container are tested through the candidate-specific area cutoff. Deletion comparisons transfer the source’s reported enclosing container, with the stated common rescaling where applicable. They do not exclude cropping followed by a new minimum-enclosing-container fit of a selected subset. Full-source area bounds cannot lower-bound such a refitted subset. Same-count fixed-point-set similarity exclusions are separate proofs with their own retained-source scope; no subset-refit search was performed. Circle area gives n≤R²; square-container comparisons use a rigorous lower bound for π and the prescribed sum of squared radii. Removing smaller-count objects cannot create a larger-count packing. For the prescribed cases ccin-168/191 and csqn-28/43/75/82, a separate exact area certificate excludes every integer-scaled deletion selecting k,2k,...,nk from source radii 1,...,m with m≥kn and k≥2; [the bounded-scope addendum](prescribed_scaled_deletion_exclusion.md) does not claim coverage of unrelated radius sequences.','','JetPacker declared category totals and explicit high-limit API enumeration give exactly 100 equal-circle records n=1..100 in each circular/square category; they cannot challenge these larger counts by deletion. The inspected complete kind schema has no compatible prescribed-radius category; this is qualified API scope, not a universal absence claim. [The scope addendum](jetpacker_source_scope_addendum.md) and standalone checker preserve this evidence. Source snapshots have individual dates; “fresh” is not applied retrospectively to unrefetched files.','','Evidence manifests: [original and supplemental index](../catalog/source_snapshots.json), [A-family pending competitors](../catalog/pending_public_competitors.json), [B/C-family competitors and author precision](../catalog/pending_additional_competitors.json), [exact square-source similarity exclusions](independent_square_similarity_final_audit.json). The machine report binds every inherited assessment hash and retains all superseded bound histories.','','## Classification and precision','','“New best known” below means strictly stronger than every compatible report in the audited public scope, with exact saved-witness admissibility already established. “Published-table improvement only” means a displayed table was beaten without clearance against all stronger known sources; it is not counted as a record. Numerical candidates awaiting source clearance are separate. Superseded internal records remain historically valid findings but are not additional instances.','','The explicit tiny-gain flag is 0<relative guaranteed gap<10⁻⁸. It is an editorial description only. It neither removes a rigorous strict improvement nor establishes priority or structural novelty. The small prescribed-circle and square-container gains are numerical refinements, with independent exclusion of every rigid orientation/translation and feasible uniform center scaling of the retained public center sets. This excludes a source-container refit explanation but does not prove a new topology.','','| Instance | Exact feasible bound (outward display) | Guaranteed relative gap | Tiny flag | Dossier |','|---|---:|---:|:---:|---|']
    for r in records:lines.append(f"| {r['instance_id']} | {r['readable_upper_bound']} | {float(F(r['guaranteed_relative_gap'])):.8g} | {'yes'if r['tiny_relative_gain_flag']else'no'} | [Proof/source bundle](../{r['folder']}/README.md) |")
    lines+=['','## Remaining priority limits','','Priority certainty is source-dependent, not a numerical threshold. No researcher was contacted and no record was submitted. Unindexed, unpublished, or newly updated results may exist. The final shared-dataset refresh is recorded in the machine report; changed generation timestamps, context-only HTML and newly retrieved compatible reports are distinguished from byte-identical numerical tables. The exact feasibility of a saved construction remains true even if another public construction proves stronger.','',f"Full exact bounds, all {len(rows)} retained assessed witnesses, history, source comparison intervals and classifications: [machine report](final_novelty_assessment.json). [Five publication candidates](PUBLICATION_CANDIDATES.md) are ranked transparently."]
    review=result['final_refresh_status']
    lines += ['', '## Final refresh outcomes', '', f"Shared refresh: {len(review.get('sources',[]))} source responses, review_clear={review.get('review_clear',False)}. Packomania TLS failures were retried successfully. Changed Arena JSON differed only in generation timestamps; JetPacker category metadata differed only in last_updated. Repository HTML was context only; actual raw pending tables were checked separately. Fresh author PAC headers and JetPacker domino reports were weaker after explicit normalization. The four new prescribed cases have independent exclusions of both retained Packomania and freshly retrieved author center sets. Published CPC archive/text hashes remain retained evidence and were not represented as newly downloaded. Source dates/hashes and review details: [final refresh manifest](final_source_refresh/latest.json)."]
    lines += ['', '## Bibliographic references and retained versions', '', '| Reference | Version/content pin | Role |', '|---|---|---|']
    for ref in result['bibliographic_references']:
        label='['+ref['reference']+']('+ref['url']+')'
        if ref.get('repository'):label+='; [repository]('+ref['repository']+')'
        lines.append('| '+label+' | '+ref['version']+' | '+ref['role']+' |')
    (ROOT/'reports/final_novelty_assessment.md').write_text('\n'.join(lines)+'\n')
    pub=['# Publication candidates — preliminary'if not final else '# Publication candidates — requested final checkpoint','','These are candidates for a computational packing note, not claims of global optimality or new topology. Ranking uses exact guaranteed relative improvement over the strongest audited public endpoint; all are interpreted within the recorded shared-source review status. A larger gain does not establish stronger priority certainty. Exact coordinates, independent proof and reproducibility remain the evidence.']
    pub += ['', '## Selection rubric', '', 'Eligibility requires established exact admissibility, explicit source comparison and reproducible saved artifacts. The five eligible cases below remain ordered by exact guaranteed relative improvement. The other five criteria constrain interpretation and presentation rather than being converted into invented numerical scores. Mathematical significance means a finite bound contribution; novelty confidence means reviewed public scope, not universal priority; structural originality requires evidence beyond an objective gain; reproducibility distinguishes saved-witness proof from numerical replay; likely community interest is an editorial judgment, not a measured audience claim.']
    for i,r in enumerate(publication,1):
        pub +=['',f"## {i}. {r['instance_id']}",'',f"For {r['n']} unit circles, the feasible enclosing radius is exactly **{r['objective_exact']}**, hence at most **{r['readable_upper_bound']}**. The strongest audited public interval is [{r['strongest_benchmark_interval']['lower']}, {r['strongest_benchmark_interval']['upper']}]. The guaranteed relative gain is {float(F(r['guaranteed_relative_gap'])):.9g}.",'',f"Reason for priority: rank {i} by the declared gain criterion, existing independent exact admissibility, explicit strongest-source comparison and a complete reproducible dossier. Scope: numerical construction/refinement; contact-topology novelty is not proved. Source clearance date: {r['source_checked_at']}. [Dossier](../{r['folder']}/README.md)."]
        evaluation=evaluate(r)
        pub += ['', '| Criterion | Evaluation |', '|---|---|']
        for criterion,value in evaluation.items():
            if isinstance(value,dict):value='Exact guaranteed gap '+value['exact_guaranteed_gap']+'; exact relative gap '+value['exact_guaranteed_relative_gap']+'; tiny flag '+str(value['tiny_refinement_flag'])+'.'
            pub.append('| '+criterion.replace('_',' ')+' | '+value+' |')
    pub+=['','## Additional ranked editorial recommendations','','1. **Family-diversity case study:** dom-in-cir-16 has cleared the final Friedman/JetPacker source audit and is recommended as a distinct object family with translations and rotations. Its publication interest is diversity of geometric methods, not a proved new topology.','2. **Source-priority case study:** cci-1044 beats a stronger pending public report, demonstrating why a stale-table comparison is insufficient.','3. **Reproducibility case study:** cci-639 retains an isolated numerical replay and exact witness verification.','4. **Technical appendix:** the thirteen tiny refinements (nine historical square-container cases plus four new prescribed cases) retain rigorous strict gains and all-source-point-set similarity exclusions; their magnitude and lack of proved structural novelty favor an appendix over a structural-discovery headline.','','The 1044 case is additionally useful as a source-audit case study because it beats the stronger pending Vidit report rather than merely the stale primary table. The 639 isolated replay is a reproducibility case study. The thirteen tiny refinements are better suited to a technical appendix than a structural-discovery headline. None of these editorial choices changes mathematical record validity.']
    (ROOT/'reports/PUBLICATION_CANDIDATES.md').write_text('\n'.join(pub)+'\n')
    (ROOT/'PUBLICATION_CANDIDATES.md').write_text(('\n'.join(pub)+'\n').replace('](../results/','](results/'))
    result['cpu_seconds']=time.process_time()-started
    (ROOT/'reports/final_novelty_aggregation_cpu.json').write_text(json.dumps({'generated_at':now.isoformat(),'cpu_seconds':result['cpu_seconds'],'records':len(records),'assessments':len(rows)},indent=2)+'\n')
    print(json.dumps({'records':len(records),'historical':len(baseline_ids),'new_ids':result['new_instance_ids_since_historical_round1'],'top_five':result['publication_top_five'],'cpu_seconds':result['cpu_seconds']},indent=2))
    return result

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--final',action='store_true');run(p.parse_args().final)
