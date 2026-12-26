"""Read-only comparison of frozen A instances against additional public reports.

These are reported competitors, not independent certificates. No frozen benchmark
is mutated. Decimal uncertainty and square roots use exact rational intervals.
"""
from pathlib import Path
from fractions import Fraction as F
from decimal import Decimal
from datetime import datetime, timezone
import csv,hashlib,json,re
from ..verify import _Interval, _isqrt_interval

SOURCE_DIR=Path('results/certified/cci-488-round-1-seed-2727676723/novelty_sources')

def displayed(s):
    value=F(s); exp=Decimal(s).as_tuple().exponent
    ulp=F(10)**exp
    return value-ulp,value+ulp

def build(root='.'):
    root=Path(root); d=root/SOURCE_DIR; competitors=[]
    ratio=root/'catalog/raw/cci-ratio.txt'
    for line in ratio.read_text().splitlines():
        n,value=line.split();lo,hi=displayed(value)
        competitors.append(dict(n=int(n),lower=lo,upper=hi,source='https://www.packomania.com/cci/txt/ratio.txt',source_path=str(ratio),kind='primary_table',coordinates_url=f'https://www.packomania.com/cci/txt/cci{n}.txt'))
    vp=d/'vidigoat-optimization-records-packomania-SUMMARY.tsv'
    for row in csv.DictReader(vp.open(),delimiter='\t'):
        if row['category']!='cci':continue
        lo,hi=displayed(row['new_radius'])
        competitors.append(dict(n=int(row['N']),lower=1/hi,upper=1/lo,source='https://github.com/vidigoat/optimization-records/blob/main/packomania/SUMMARY.tsv',source_path=str(vp),kind='pending_public_bundle',coordinates_url='https://github.com/vidigoat/optimization-records/releases/download/v1.0/packings.zip',source_radius=row['new_radius']))
    for section in ['sm1','mmc2']:
        p=d/f'basurto2026-{section}.txt'
        rows=re.findall(r'N\s*=\s*(\d+).*?η\s*=\s*([\d.]+).*?RC\s*=\s*([\d.]+)',p.read_text(),re.S)
        for n,eta,rc in rows:
            lo,hi=displayed(eta);iv=_isqrt_interval(_Interval(F(n)/hi,F(n)/lo),digits=60)
            competitors.append(dict(n=int(n),lower=iv.lo,upper=iv.hi,source='https://doi.org/10.1016/j.cpc.2025.109990',source_path=str(p),kind='published_2026_supplement',coordinates_url=None,coordinate_status='only diagrams and objective values in publisher supplement',density=eta,source_radius=rc))
    catalog=root/'catalog/frozen_instances.jsonl'
    if not catalog.exists():catalog=root/'catalog/instances.jsonl'
    instances=[json.loads(x) for x in catalog.read_text().splitlines()];rows=[]
    for x in instances:
        if x['group']!='A':continue
        oldlo=F(x['benchmark']['interval']['lower']);oldhi=F(x['benchmark']['interval']['upper'])
        admissible=[c for c in competitors if c['n']>=x['n'] and F(c['n'])<oldhi*oldhi]
        better=[c for c in admissible if c['upper']<oldlo]
        better.sort(key=lambda c:c['upper'])
        row={'id':x['id'],'n':x['n'],'frozen_interval':x['benchmark']['interval'],'stronger_public_reports':[]}
        for c in better:
            z={k:(str(v) if isinstance(v,F) else v) for k,v in c.items()};z['transfer']='same_n' if c['n']==x['n'] else 'delete_objects';z['independently_certified']=False
            row['stronger_public_reports'].append(z)
        rows.append(row)
    result={'created_at':datetime.now(timezone.utc).isoformat(),'frozen_catalog_sha256':hashlib.sha256(catalog.read_bytes()).hexdigest(),'policy':'Supplemental reported competitor overlay only. No independent feasibility certification or silent frozen-catalog modification. Intervals enclose displays by one final decimal unit; canonical unit-circle R is reciprocal source radius or sqrt(n/density). All larger-n deletion transfers with possible stronger radius checked.','competing_source_counts':{kind:sum(c['kind']==kind for c in competitors) for kind in sorted({c['kind'] for c in competitors})},'instances':rows}
    (root/'catalog/pending_public_competitors.json').write_text(json.dumps(result,indent=2)+'\n')
    return result
if __name__=='__main__':
    r=build();better=[x for x in r['instances'] if x['stronger_public_reports']];print(json.dumps({'checked':len(r['instances']),'stronger':len(better),'ids':[x['id'] for x in better]},indent=2))
