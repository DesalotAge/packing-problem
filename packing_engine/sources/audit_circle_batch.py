"""Fresh, provenance-preserving public audit for equal-circle record candidates.

python3 -m packing_engine.sources.audit_circle_batch --n 1061 1111 1128
Uses retained public competitor snapshots and fresh Packomania/Arena data.
This never changes a classification or asserts witness admissibility. Any new
literature/source discovery must be added explicitly; this is not web search.
"""
from pathlib import Path
from fractions import Fraction as F
from datetime import datetime,timezone
import argparse,csv,hashlib,json,re,shutil,time,runpy,shlex
from ..catalogue import Catalogue
from .pending_audit import displayed
from ..verify import _Interval,_isqrt_interval
ROOT=Path(__file__).resolve().parents[2]
SHARED=Path('results/certified/cci-488-round-1-seed-2727676723/novelty_sources')

def select_cases(ns=None,folders=None,root=ROOT):
 """Resolve explicit candidate folders or preserve original round-one selection.

 Refuses duplicate n, paths outside certified/, inconsistent identities and
 nonunit objects. It does not assert geometry. Witness byte hashes are retained
 so a concurrent change during network retrieval aborts before audit writes.
 """
 root=Path(root).resolve();base=(root/'results/certified').resolve()
 if bool(ns)==bool(folders):raise ValueError('Select either counts or explicit folders')
 cases={}
 paths=[]
 if folders:
  paths=[(Path(p) if Path(p).is_absolute() else root/Path(p)).resolve()for p in folders]
 else:
  for n in ns:
   matches=list(base.glob(f'cci-{n}-round-1-*'))
   if len(matches)!=1:raise ValueError(f'Need exactly one original round1 folder for {n}: {matches}')
   paths.append(matches[0])
 for p in paths:
  if p.parent!=base or not p.is_dir():raise ValueError('Candidate must be a direct certified/ subfolder')
  match=re.match(r'^cci-(\d+)-',p.name)
  if not match:raise ValueError('Candidate folder lacks circle-count identity')
  n=int(match.group(1));raw=(p/'witness.json').read_bytes();w=json.loads(raw)
  if n in cases:raise ValueError('Duplicate count in batch; audit separately to preserve distinct witnesses')
  if w.get('family')!='circles_in_circle' or w.get('n')!=n or len(w.get('objects',[]))!=n:raise ValueError('Witness problem mismatch')
  if F(w['container']['radius'])<=0 or any(F(o['r'])!=1 for o in w['objects']):raise ValueError('Requires positive container and equal unit radii')
  for name in ['instance.json','assessment.json']:
   if (p/name).exists():
    info=json.loads((p/name).read_text());ident=info.get('instance_id',info.get('id'))
    if ident is not None and ident!=f'cci-{n}':raise ValueError('Folder metadata identity mismatch')
  cases[n]={'path':p,'witness':w,'witness_file_sha256':hashlib.sha256(raw).hexdigest(),
            'witness_sha256':hashlib.sha256(json.dumps(w,sort_keys=True,separators=(',',':')).encode()).hexdigest()}
 return cases

def run(ns=None,root=ROOT,folders=None):
 start=time.process_time();root=Path(root).resolve();src=root/SHARED;stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
 cases=select_cases(ns,folders,root);ns=list(cases)
 cat=Catalogue(root=root,refresh=True);cat.packomania('cci',ns);cat.arena_crosscheck()
 if {x['n']for x in cat.instances}!=set(cases):raise ValueError('Fresh primary source did not return every requested count')
 for case in cases.values():
  if hashlib.sha256((case['path']/'witness.json').read_bytes()).hexdigest()!=case['witness_file_sha256']:raise ValueError('Selected witness changed during source retrieval')
 source_meta={Path(e['path']).name:e for e in json.loads((src/'manifest.json').read_text())}
 results=[]
 for x in cat.instances:
  n=x['n'];case=cases[n];p=case['path'];d=p/'novelty_sources';d.mkdir(exist_ok=True);manifest=[]
  # Preserve prior audit artifacts before refreshing mutable convenience names.
  if (p/'novelty_audit.json').exists():
   previous=p/'novelty_audit_history'/stamp;previous.mkdir(parents=True)
   for name in ['novelty_audit.json','novelty_audit.md','fresh_primary_benchmark_audit.json','check_public_comparison.py']:
    if (p/name).exists():shutil.copyfile(p/name,previous/name)
   if (d/'manifest.json').exists():shutil.copytree(d,previous/'novelty_sources')
  def keep(path,name,url,retrieved=None):
   raw=Path(path).read_bytes();digest=hashlib.sha256(raw).hexdigest();immutable=root/'catalog/raw/sha256'/digest
   if not immutable.exists():immutable.write_bytes(raw)
   q=d/name;q.write_bytes(raw);manifest.append({'url':url,'path':str(q.relative_to(root)),'sha256':digest,'immutable_path':str(immutable.relative_to(root)),'retrieved_at':retrieved,'observed_source_file_modified_at':datetime.fromtimestamp(Path(path).stat().st_mtime,timezone.utc).isoformat(),'timestamp_note':'Retrieval time is copied only when explicitly logged; modification time is not a retrieval timestamp.'})
  b=x['benchmark']
  for e in cat.snapshots:
   if e['url'] in [b['source_url'],b['coordinate_url'],'https://www.packomania.com/cci/txt/ratio.txt','https://minmaxarena.com/data/circle-circle-packing.json']:
    keep(root/e['path'],Path(e['cache_path']).name,e['url'],e['retrieved_at'])
  for name in ['moki-MANIFEST.csv','vidigoat-optimization-records-packomania-SUMMARY.tsv','basurto2026-sm1.txt','basurto2026-mmc2.txt','pending-requests.html','source-2.txt','source-3.txt']:
   e=source_meta[name];keep(src/name,name,e.get('url'),e.get('retrieved_at'))
   if e.get('file_written_at'):manifest[-1]['source_reported_file_written_at']=e['file_written_at']
  keep(root/'reports/muellan-source-audit/equal-circle-R.tsv','muellan-equal-circle-R.tsv','https://github.com/muellan/packing/tree/master/min-Circle/min-Circle(Circle)')
  w=case['witness'];r=F(w['container']['radius']);cut=int(r*r)+1;comparisons=[];primary=[];vidit=[];cpc=[];muellan=[]
  ratio={int(k):v for k,v in (z.split() for z in (d/'cci-ratio.txt').read_text().splitlines())}
  def add(kind,k,lo,hi,**extra):
   row={'kind':kind,'n':k,'lower':str(lo),'upper':str(hi),**extra};comparisons.append(row);return row
  for k in range(n+1,cut):
   lo,hi=displayed(ratio[k]);primary.append(add('primary',k,lo,hi,radius_display=ratio[k]))
  for row in csv.DictReader((d/'vidigoat-optimization-records-packomania-SUMMARY.tsv').open(),delimiter='\t'):
   if row['category']=='cci' and n<=int(row['N'])<cut:
    lo,hi=displayed(row['new_radius']);vidit.append(add('vidit',int(row['N']),1/hi,1/lo,source_radius=row['new_radius']))
  if any(e['shelf']=='cci' for e in csv.DictReader((d/'moki-MANIFEST.csv').open())):raise ValueError('New Moki cci scope requires explicit normalization audit')
  for row in csv.DictReader((d/'muellan-equal-circle-R.tsv').open(),delimiter='\t'):
   if n<=int(row['n'])<cut:
    lo,hi=displayed(row['R']);muellan.append(add('muellan',int(row['n']),lo,hi,source_radius=row['R']))
  for section in ['sm1','mmc2']:
   for k,eta,rc in re.findall(r'N\s*=\s*(\d+).*?η\s*=\s*([\d.]+).*?RC\s*=\s*([\d.]+)',(d/f'basurto2026-{section}.txt').read_text(),re.S):
    if n<=int(k)<cut:
     lo,hi=displayed(eta);iv=_isqrt_interval(_Interval(F(k)/hi,F(k)/lo),digits=60);cpc.append(add('cpc',int(k),iv.lo,iv.hi,density=eta,paper_cavity_radius=rc))
  better=[e for e in comparisons if F(e['upper'])<r];unresolved=[e for e in comparisons if F(e['lower'])<=r<=F(e['upper'])];primary_ok=r<F(b['interval']['lower']);supports=primary_ok and not better and not unresolved
  a={'checked_at':datetime.now(timezone.utc).isoformat(),'n':n,'candidate_radius':str(r),'candidate_decimal':w['container']['radius'],'primary_benchmark':b,'strict_primary_gap_lower':str(F(b['interval']['lower'])-r),'beats_fresh_primary':primary_ok,'novelty_audit_supports_improvement':supports,'recommendation':'A only after separate independent admissibility audit passes' if supports else ('No A recommendation; candidate does not strictly beat the fresh primary interval' if not primary_ok else 'No A recommendation; stronger or unresolved public comparison exists'),'admissibility_not_asserted_by_this_audit':True,'area_exclusion_n_at_least':cut,'candidate_R_squared':str(r*r),'primary_larger_n_checks':primary,'vidit_relevant_checks':vidit,'cpc2026_relevant_checks':cpc,'muellan_relevant_checks':muellan,'all_relevant_public_comparisons':comparisons,'stronger_public_competitors':better,'unresolved_public_comparisons':unresolved,'moki_cci_rows':0,'regenerate_command':'python3 -m packing_engine.sources.audit_circle_batch --n '+str(n),'source_scope':'Fresh primary table, ratios, coordinates and Arena; retained same-day pending bundles, both circular CPC2026 supplements, Müller summary and required website scope snapshots.','limitations':['This audit does not certify witness geometry.','Finite source review cannot exclude unindexed or unpublished results.','No source classification is changed and no external submission is made.']}
  a.update({'candidate_witness_file_sha256':case['witness_file_sha256'],'candidate_witness_sha256':case['witness_sha256'],
            'candidate_folder':str(p.relative_to(root)),
            'regenerate_command':'python3 -m packing_engine.sources.audit_circle_batch --folders '+shlex.quote(str(p.relative_to(root)))})
  reports=[{'kind':'fresh_primary','n':n,**b['interval'],'source_url':b['source_url']}]+comparisons
  strongest={'lower':str(min(F(v['lower'])for v in reports)),'upper':str(min(F(v['upper'])for v in reports))}
  a.update({'strongest_comparison_interval':strongest,'strongest_reported_sources':[v for v in reports if F(v['lower'])==F(strongest['lower']) or F(v['upper'])==F(strongest['upper'])],
            'strict_strongest_gap_lower':str(F(strongest['lower'])-r)})
  (p/'fresh_primary_benchmark_audit.json').write_text(json.dumps({'instances':[x],'sources':cat.snapshots,'checked_at':a['checked_at']},indent=2)+'\n');(p/'novelty_audit.json').write_text(json.dumps(a,indent=2)+'\n');(d/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n');shutil.copyfile(root/'packing_engine/templates/check_circle_public_comparison.py',p/'check_public_comparison.py')
  runpy.run_path(str(p/'check_public_comparison.py'),run_name='__main__')
  (p/'novelty_audit.md').write_text(f'''# Public novelty audit: {n} unit circles

Audit date: {a['checked_at']}. Candidate enclosing radius **{a['candidate_decimal']}** (exactly {r}). Fresh [Packomania](https://www.packomania.com/cci/cci.html) gives **{b['value']}**. Strict gap over the conservative lower display endpoint: {a['strict_primary_gap_lower']}.

Public audit supports improvement: **{supports}**. Recommendation: {a['recommendation']}. This does not assert global optimality or acceptance by a record maintainer.

All primary cases n={n+1} through {cut-1} and every relevant pending Vidit, CPC2026 circular, and Müller case were compared. Removing objects transfers a larger-n construction; area excludes n≥{cut}, since R²≥n is necessary for unit disks. Moki has no equal-circle-in-circle shelf. The JSON records all comparison intervals, including any stronger or unresolved competitor. Arena's current matching data were checked; Friedman and Squaremath source scopes were retained from the same-day source review.

Run `python3 check_public_comparison.py` for standard-library reproduction of comparisons, relevant-case counts and hashes. Run `{a['regenerate_command']}` from the project root to fetch fresh primary data and regenerate for this exact folder using all retained competitor datasets. Existing artifacts are archived before replacement; source bytes are also stored by SHA256. New literature discoveries must explicitly be incorporated; this command is not an exhaustive web search. No external submission or contact occurred.
''')
  results.append({'n':n,'directory':str(p.relative_to(root)),'supports_novelty':supports,'candidate':str(r),'gap':a['strict_primary_gap_lower'],'area_cutoff':cut,'stronger':len(better),'unresolved':len(unresolved)})
 output={'created_at':datetime.now(timezone.utc).isoformat(),'instances':results,'cpu_seconds':time.process_time()-start};(root/'reports'/f'circle_batch_audit_{stamp}.json').write_text(json.dumps(output,indent=2)+'\n');return output
if __name__=='__main__':
 parser=argparse.ArgumentParser(description=__doc__);group=parser.add_mutually_exclusive_group(required=True);group.add_argument('--n',type=int,nargs='+');group.add_argument('--folders',nargs='+');args=parser.parse_args();print(json.dumps(run(args.n,folders=args.folders),indent=2))
