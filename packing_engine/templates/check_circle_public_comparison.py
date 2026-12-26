"""Standalone source arithmetic checker; admissibility is checked separately."""
from pathlib import Path
from fractions import Fraction as F
from decimal import Decimal
import json,csv,re,hashlib
p=Path(__file__).resolve().parent;d=p/'novelty_sources';a=json.loads((p/'novelty_audit.json').read_text());n=a['n'];r=F(a['candidate_radius']);cut=a['area_exclusion_n_at_least']
if 'candidate_witness_file_sha256' in a:
 raw=(p/'witness.json').read_bytes();w=json.loads(raw)
 assert hashlib.sha256(raw).hexdigest()==a['candidate_witness_file_sha256']
 assert hashlib.sha256(json.dumps(w,sort_keys=True,separators=(',',':')).encode()).hexdigest()==a['candidate_witness_sha256']
 assert w['family']=='circles_in_circle' and w['n']==n and len(w['objects'])==n
 assert all(F(o['r'])==1 for o in w['objects']) and F(w['container']['radius'])==r
def iv(s):
 v=F(s);u=F(10)**Decimal(s).as_tuple().exponent;return v-u,v+u
assert cut-1<=r*r<cut
ratios={int(k):v for k,v in (z.split() for z in (d/'cci-ratio.txt').read_text().splitlines())}
assert [x['n'] for x in a['primary_larger_n_checks']]==list(range(n+1,cut))
checks=[]
for k in range(n+1,cut):checks.append(('primary',k,*iv(ratios[k])))
for x in csv.DictReader((d/'vidigoat-optimization-records-packomania-SUMMARY.tsv').open(),delimiter='\t'):
 if x['category']=='cci' and n<=int(x['N'])<cut:
  lo,hi=iv(x['new_radius']);checks.append(('vidit',int(x['N']),1/hi,1/lo))
assert not any(x['shelf']=='cci' for x in csv.DictReader((d/'moki-MANIFEST.csv').open()))
for x in csv.DictReader((d/'muellan-equal-circle-R.tsv').open(),delimiter='\t'):
 if n<=int(x['n'])<cut:checks.append(('muellan',int(x['n']),*iv(x['R'])))
# Density comparisons are squared, avoiding square roots entirely.
for section in ['sm1','mmc2']:
 for k,eta,rc in re.findall(r'N\s*=\s*(\d+).*?η\s*=\s*([\d.]+).*?RC\s*=\s*([\d.]+)',(d/f'basurto2026-{section}.txt').read_text(),re.S):
  if n<=int(k)<cut:
   lo,hi=iv(eta);checks.append(('cpc_squared',int(k),F(k)/hi,F(k)/lo))
better=[];unresolved=[]
for kind,k,lo,hi in checks:
 target=r*r if kind=='cpc_squared' else r;label=('cpc' if kind=='cpc_squared' else kind,k)
 if hi<target:better.append(label)
 elif lo<=target:unresolved.append(label)
assert sorted(better)==sorted((x['kind'],x['n']) for x in a['stronger_public_competitors'])
assert sorted(unresolved)==sorted((x['kind'],x['n']) for x in a['unresolved_public_comparisons'])
assert len(checks)==len(a['all_relevant_public_comparisons'])
primary_ok=r<F(a['primary_benchmark']['interval']['lower'])
assert a['novelty_audit_supports_improvement']==(primary_ok and not better and not unresolved)
if 'strongest_comparison_interval' in a:
 intervals=[a['primary_benchmark']['interval']]+a['all_relevant_public_comparisons']
 strongest=a['strongest_comparison_interval']
 assert F(strongest['lower'])==min(F(x['lower'])for x in intervals)
 assert F(strongest['upper'])==min(F(x['upper'])for x in intervals)
 assert F(a['strict_strongest_gap_lower'])==F(strongest['lower'])-r
for e in json.loads((d/'manifest.json').read_text()):
 q=d/Path(e['path']).name;assert hashlib.sha256(q.read_bytes()).hexdigest()==e['sha256'],q
print('PASS: source arithmetic, complete relevant lists and hashes; novelty audit supports improvement:',a['novelty_audit_supports_improvement'])
