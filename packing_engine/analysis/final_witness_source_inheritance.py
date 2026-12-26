"""Versioned final source-only packaging of already certified stronger R2 witnesses.

Default is inventory only. --package requires the shared final refresh to pass.
No geometry functions are imported or called; no objective contraction occurs.
"""
from pathlib import Path
from fractions import Fraction as F
from datetime import datetime,timezone
import argparse,hashlib,json,shutil,time,runpy
ROOT=Path(__file__).resolve().parents[2]
def load(p):return json.loads(p.read_text())
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def canonical(v):return hashlib.sha256(json.dumps(v,sort_keys=True,separators=(',',':')).encode()).hexdigest()

CHECKER='''from pathlib import Path
from fractions import Fraction as F
import hashlib,json,runpy
p=Path(__file__).resolve().parent
load=lambda name:json.loads((p/name).read_text())
sha=lambda path:hashlib.sha256(path.read_bytes()).hexdigest()
canonical=lambda v:hashlib.sha256(json.dumps(v,sort_keys=True,separators=(',',':')).encode()).hexdigest()
m=load('source_inheritance.json')
for name,h in m['file_hashes'].items():assert sha(p/name)==h,name
w=load('witness.json');c=load('certificate.json');i=load('instance.json')
assert c['valid'] and c['canonical_binding_valid']
assert canonical(w)==c['witness_sha256']==m['witness_sha256']
assert canonical(i)==c['instance_sha256']
assert c['instance_id']==i['id']==m['instance_id']
q=F(c['objective']);assert q==F(m['new_objective'])<F(m['prior_record_objective'])
assert q<F(m['strongest_comparison_interval']['lower'])
refresh=load('final_source_refresh_manifest.json')
assert refresh['review_clear'] and not refresh['review_required']
for row in refresh['sources']:
 assert row.get('final_review_kind')
 if row['status']=='UNCHANGED':assert row['sha256']in {r['sha256']for r in row['prior_snapshots']}
 assert sha(p.parent/'_shared_sources'/Path(row['path']).name)==row['sha256']
baseline=load('baseline_record_assessment.json');assert baseline['novelty_verified']
assert F(baseline['certified_objective'])==F(m['prior_record_objective'])
parent=load('parent_source_audit/novelty_audit.json')
old=parent.get('candidate_radius',parent.get('candidate_side'))
assert old is not None and q<=F(old)
assert parent['novelty_audit_supports_improvement']
runpy.run_path(str(p/'parent_source_audit/check_public_comparison.py'),run_name='__main__')
print('PASS: established certificate binding, strict source inheritance and reviewed fresh source hashes. Geometry was not rerun.')
'''

def run(package=False):
    start=time.process_time();baseline=load(ROOT/'reports/final_novelty_assessment.json')['records'];known={r['instance_id']:r for r in baseline};best={};unmatched=[]
    for cp in sorted((ROOT/'results/certified').glob('*-round-2-*/certificate.json')):
        c=load(cp)
        if not c.get('valid')or not c.get('canonical_binding_valid'):continue
        ident=c.get('instance_id');q=F(c['objective'])
        if ident not in known:
            ap=cp.parent/'assessment.json';a=load(ap)if ap.exists()else{}
            if a.get('comparison',{}).get('strictly_better_than_entire_interval'):unmatched.append({'instance_id':ident,'folder':str(cp.parent.relative_to(ROOT)),'reason':'no same-instance cleared audit in baseline; explicit source comparison required'})
            continue
        if q<F(known[ident]['objective_exact'])and(ident not in best or q<F(best[ident]['objective'])):best[ident]={'folder':cp.parent,'objective':str(q),'certificate':c}
    refresh=load(ROOT/'reports/final_source_refresh/latest.json')if (ROOT/'reports/final_source_refresh/latest.json').exists()else{}
    if package and(not refresh.get('review_clear')or refresh.get('review_required')):raise ValueError('Shared source refresh is absent or requires review; no packages created')
    entries=[]
    for ident,item in best.items():
        src=item['folder'];w=load(src/'witness.json');c=item['certificate'];experiment=load(src/'experiment.json');instance=experiment['job']['instance']
        if canonical(w)!=c['witness_sha256']or canonical(instance)!=c['instance_sha256']:raise ValueError('Established certificate binding mismatch: '+ident)
        prior=known[ident];oldfolder=ROOT/prior['folder'];auditpath=oldfolder/'novelty_audit.json';chain=[]
        while True:
            audit=load(auditpath);chain.append({'path':str(auditpath.relative_to(ROOT)),'sha256':sha(auditpath)})
            if not audit.get('parent_audit_path'):break
            auditpath=auditpath.parent/audit['parent_audit_path']
        if not audit.get('novelty_audit_supports_improvement'):raise ValueError('Parent source audit is not cleared')
        if F(item['objective'])>=F(prior['comparison_interval']['lower']):raise ValueError('No strict public interval improvement')
        entry={'instance_id':ident,'folder':str(src.relative_to(ROOT)),'objective':item['objective'],'prior_record_folder':prior['folder'],'prior_record_objective':prior['objective_exact'],'witness_sha256':c['witness_sha256'],'geometry_status':'existing canonical exact certificate accepted without rerun','source_inheritance_chain':chain,'prior_deletion_cutoff':audit.get('area_exclusion_n_at_least'),'strongest_comparison_interval':prior['comparison_interval']}
        if package:
            dest=ROOT/'results/final_dossiers'/src.name
            if dest.exists():raise ValueError('Immutable final dossier already exists: '+str(dest))
            dest.mkdir(parents=True);shared=dest.parent/'_shared_sources';shared.mkdir(exist_ok=True)
            for row in refresh['sources']:
                target=shared/Path(row['path']).name
                if not target.exists():shutil.copyfile(ROOT/row['path'],target)
            for name in ['witness.json','certificate.json','configuration.svg','experiment.json']:
                if(src/name).exists():shutil.copyfile(src/name,dest/name)
            (dest/'instance.json').write_text(json.dumps(instance,indent=2)+'\n')
            shutil.copyfile(oldfolder/'assessment.json',dest/'baseline_record_assessment.json')
            parent=dest/'parent_source_audit';parent.mkdir()
            for name in ['novelty_audit.json','novelty_audit.md','witness.json','check_public_comparison.py','fresh_primary_benchmark_audit.json','check_source_addendum.py']:
                if(auditpath.parent/name).exists():shutil.copyfile(auditpath.parent/name,parent/name)
            shutil.copytree(auditpath.parent/'novelty_sources',parent/'novelty_sources')
            shutil.copyfile(ROOT/'packing_engine/verify.py',dest/'check_certificate.py')
            (dest/'final_source_refresh_manifest.json').write_text(json.dumps(refresh,indent=2)+'\n')
            (dest/'check_source_inheritance.py').write_text(CHECKER)
            derived={'checked_at':refresh['created_at'],'n':instance['n'],'candidate_radius':item['objective'] if instance['family']=='circles_in_circle' else None,'candidate_side':item['objective'] if instance['family']!='circles_in_circle' else None,'strongest_comparison_interval':prior['comparison_interval'],'strongest_reported_sources':prior['strongest_sources'],'novelty_audit_supports_improvement':True,'parent_audit_path':'parent_source_audit/novelty_audit.json','parent_audit_sha256':sha(parent/'novelty_audit.json'),'candidate_witness_sha256':c['witness_sha256'],'scope':'Monotone same-instance source inheritance after reviewed shared final refresh; existing geometry certificate accepted, not rerun.'}
            (dest/'novelty_audit.json').write_text(json.dumps(derived,indent=2)+'\n')
            evidence={**entry,'new_objective':item['objective'],'file_hashes':{str(p.relative_to(dest)):sha(p)for p in dest.rglob('*')if p.is_file()}}
            (dest/'source_inheritance.json').write_text(json.dumps(evidence,indent=2)+'\n')
            runpy.run_path(str(dest/'check_source_inheritance.py'),run_name='__main__')
            assessment={'instance_id':ident,'category':'A','valid':True,'canonical_binding_valid':True,'certified_objective':item['objective'],'witness_sha256':c['witness_sha256'],'novelty_verified':True,'benchmark':{'interval':prior['comparison_interval'],'value':str(F(prior['comparison_interval']['upper'])),'source_url':prior['source_urls'][0],'strongest_reported_sources':prior['strongest_sources']},'source_audit_checked_at':refresh['created_at'],'source_audit_path':str((dest/'source_inheritance.json').relative_to(ROOT)),'source_audit_sha256':sha(dest/'source_inheritance.json'),'reason':'Existing exact canonical certificate plus new strict source inheritance after reviewed shared final refresh; no geometry rerun or contraction.','global_optimality_claimed':False,'prior_active_bundles':[prior['folder']]}
            (dest/'assessment.json').write_text(json.dumps(assessment,indent=2)+'\n')
            (dest/'README.md').write_text(f'''# Final witness: {ident}

The exact feasible objective is {item['objective']}. This raw round-two witness was already independently certified by the canonical exact checker. Finalization performed no geometric search, contraction or repeated pair checks.

Run `python3 check_source_inheritance.py` to check certificate bindings and the public-source comparison. Keep this folder beside `_shared_sources/` when copying it. For an optional independent full geometry rerun, use `python3 check_certificate.py witness.json --instance instance.json`; that rerun was intentionally not performed during finalization.

The original experiment is preserved in `experiment.json`. Baseline record: {prior['folder']}. Every inherited same/larger-count comparison and area exclusion transfers because this objective is strictly smaller than the earlier cleared candidate. These comparisons retain the reported source container, with any explicitly stated common rescaling; arbitrary subset cropping and new enclosing-container refits are not excluded. Full-source area cannot bound such a refitted subset. Public scope and dates remain explicit; no universal priority or global optimality is asserted.
''')
            entry['final_folder']=str(dest.relative_to(ROOT))
        entries.append(entry)
    result={'created_at':datetime.now(timezone.utc).isoformat(),'package':package,'entries':entries,'unmatched_new_instances':unmatched,'geometry_reruns':0,'new_optimization':False,'cpu_seconds':time.process_time()-start}
    (ROOT/'reports/final_witness_source_inventory.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2));return result
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--package',action='store_true');run(p.parse_args().package)
