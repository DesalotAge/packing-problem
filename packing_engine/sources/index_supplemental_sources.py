"""Append an audit-evidence index without changing original source snapshots.

No downloaded source bytes are copied or fetched. File modification timestamps
are labeled as such; they are never presented as unlogged retrieval times.
"""
from pathlib import Path
from datetime import datetime,timezone
from urllib.parse import quote
import hashlib,json,time
ROOT=Path(__file__).resolve().parents[2]

def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def author_manifest(root,kind):
 p=root/'reports'/f'{kind}-source-audit';tree=json.loads((p/'tree.json').read_text());repo='INFORMSJoC/2022.0004' if kind=='lai' else 'muellan/packing';branch='main' if kind=='lai' else 'master';rows=[]
 for path in sorted(p.iterdir()):
  if not path.is_file() or path.name=='source_manifest.json':continue
  if path.name=='tree.json':url=f'https://api.github.com/repos/{repo}/git/trees/{branch}?recursive=1'
  else:
   if kind=='lai':remote='README.md' if path.name=='README.md' else 'results/best_solutions/PECS/'+path.name
   elif path.name=='README.md':remote='README.md'
   elif path.name=='prescribed-square-L.tsv':remote='min-Square/min-Square(Circle)/min-Square(Circle,ri=i) L(n).tsv'
   elif path.name=='equal-circle-R.tsv':remote='min-Circle/min-Circle(Circle)/min-Circle(Circle,ri=1) R(n).tsv'
   else:
    choices=[x['path'] for x in tree['tree'] if Path(x['path']).name==path.name]
    if len(choices)!=1:raise ValueError('Ambiguous original author source '+str(path))
    remote=choices[0]
   url=f'https://raw.githubusercontent.com/{repo}/{branch}/'+quote(remote,safe='/')
  rows.append({'path':str(path.relative_to(root)),'url':url,'sha256':sha(path),'bytes':path.stat().st_size,'observed_file_modified_at':datetime.fromtimestamp(path.stat().st_mtime,timezone.utc).isoformat(),'retrieved_at':None,'timestamp_note':'A separate retrieval timestamp was not logged; file modification time is recorded only as filesystem evidence.'})
 result={'audit_recorded_at':datetime.now(timezone.utc).isoformat(),'scope':'Original-author full-precision solution headers, coordinates and defining README; later used in public-record and source-coordinate reconstruction audits.','repository':f'https://github.com/{repo}','git_tree_sha':tree.get('sha'),'sources':rows}
 out=p/'source_manifest.json';out.write_text(json.dumps(result,indent=2)+'\n');return out

def build(root=ROOT):
 root=Path(root);started=time.process_time();target=root/'catalog/source_snapshots.json';old=json.loads(target.read_text());original_sources=json.dumps(old['sources'],sort_keys=True);original_exclusions=json.dumps(old['exclusions'],sort_keys=True);catalog_sha=sha(root/'catalog/instances.jsonl');frozen=root/'catalog/frozen_instances.jsonl';frozen_sha=sha(frozen) if frozen.exists() else catalog_sha;authors=[author_manifest(root,k) for k in ['lai','muellan']];index=[]
 def add(path,scope,audit_dates=None):
  path=Path(path);data=json.loads(path.read_text())
  dates=[] if audit_dates is None else audit_dates
  if audit_dates is None and isinstance(data,dict):
   dates=[data[k] for k in ['checked_at','created_at','generated_at','audit_recorded_at'] if isinstance(data.get(k),str)]
  index.append({'path':str(path.relative_to(root)),'sha256':sha(path),'scope':scope,'audit_dates':dates,'date_note':'Dates are copied from audit metadata, not inferred retrieval times.' if dates else 'No audit timestamp is recorded in this manifest; see underlying source metadata.','indexed_at':datetime.now(timezone.utc).isoformat()})
 for name,scope in [
  ('catalog/pending_public_competitors.json','All 90 A instances: stronger reported circle-in-circle competitors, pending bundle and 2026 paper/deletion audit.'),
  ('catalog/pending_additional_competitors.json','All 179 B/C instances: compatible pending bundles, unsupported definitions and seven original-author full-precision square bounds.'),
  ('catalog/exact_bound_overrides.json','Exact/radical published-expression arithmetic refinements; no independent source-configuration validity claim.'),
  ('catalog/extra_seeds/manifest.json','Six supplemental public square-in-circle starting configurations with provenance.'),
  ('catalog/extra_seeds/vidit-manifest.json','Vidit public coordinate release and four selected equal-circle seeds, including deletion transfer.')]:
  add(root/name,scope)
 optional=root/'catalog/extra_seeds/ostashev/manifest.json'
 if optional.exists():add(optional,'Pinned public square-packing coordinates; converted numerical starts, none stronger than current checkpoints; not adopted.')
 optional=root/'catalog/extra_seeds/contracted_circles/manifest.json'
 if optional.exists():add(optional,'Internal numerical conversions of strongest certified circle witnesses; prior achieved bounds are not new search gains.')
 optional=root/'catalog/extra_seeds/square_neighbors/manifest.json'
 if optional.exists():add(optional,'Public square source witnesses at n=102,105,108, converted without repair or optimization to numerical starts for neighboring-count deletion-transfer pilots; completed controlled pilot did not justify method adoption.')
 for p in authors:add(p,'Original-author precision and coordinate audit: '+p.parent.name)
 optional=root/'catalog/extra_seeds/l_in_l/manifest.json'
 if optional.exists():add(optional,'Nine canonical L-in-L source diagrams and audited short-side normalization; raster fits are not source coordinates.')
 for name,scope in [
  ('reports/final_source_refresh/latest.json','Final47-response shared source review, metadata-only differences, currentauthor/PAC/Jetnormalization and precise retrieval dates.'),
  ('reports/final_optional_precision_evidence.json','Hash-bound Packomania and original-author similarity exclusions forfournewprescribed cases; existing geometry certificates accepted.'),
  ('reports/prescribed_scaled_deletion_exclusion.json','Exact reported-container integer-scaled deletion exclusions for sixprescribed cases; no arbitrarysubsetrefit claim.'),
  ('reports/l_in_l_family_sources/current_records_scope.json','JetPacker observed complete category scope for the captured34-record index; raw API hashes, declared totals and explicit high-limit queries, not global internet completeness.'),
  ('reports/l_in_l_family_sources/strip23_source_manifest.json','Primary rectangle-bound reference and direct JetPacker23-L domino query; no below-height6 construction established.'),
  ('reports/l_in_l_family_sources/manifest.json','Primary reptiling literature and JetPacker public API/docs source snapshots with retrieval timestamps and hashes.'),
  ('reports/l_in_l_family_sources/jetpacker_layouts/manifest.json','JetPacker L-in-L source configurations for nine selected counts and all area-relevant larger-count transfers; numerical reports, not exact certificates.'),
  ('catalog/jetpacker_l_in_l_competitors.json','Normalized JetPacker L-in-L public comparisons; all42 relevant reported bounds weaker than Friedman; queued inputs unchanged.')]:
  optional=root/name
  if optional.exists():add(optional,scope)
 for p in sorted((root/'results/certified').glob('*/novelty_sources/manifest.json')):
  audit=p.parent.parent/'novelty_audit.json';a=json.loads(audit.read_text()) if audit.exists() else {};dates=[a['checked_at']] if isinstance(a.get('checked_at'),str) else []
  add(p,'Per-case public novelty source snapshots: '+p.parent.parent.name,dates)
 for p in sorted((root/'results/final_dossiers').glob('*/final_source_refresh_manifest.json')):
  add(p,'Final per-case source review binding: '+p.parent.name)
 old['supplemental_evidence_manifests']=index;old['supplemental_indexed_at']=datetime.now(timezone.utc).isoformat();old['supplemental_frozen_catalog_sha256']=frozen_sha;old['supplemental_active_catalog_sha256']=catalog_sha
 assert json.dumps(old['sources'],sort_keys=True)==original_sources and json.dumps(old['exclusions'],sort_keys=True)==original_exclusions
 target.write_text(json.dumps(old,indent=2)+'\n');assert sha(root/'catalog/instances.jsonl')==catalog_sha
 return {'original_sources_preserved':len(old['sources']),'supplemental_manifests':len(index),'case_manifests':sum('Per-case' in x['scope'] for x in index),'frozen_catalog_sha256':frozen_sha,'cpu_seconds':time.process_time()-started}
if __name__=='__main__':print(json.dumps(build(),indent=2))
