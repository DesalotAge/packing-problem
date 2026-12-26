"""Compare selected B/C instances with compatible public pending manifests.

Read-only catalogue audit: no source code from public bundles is executed and
no external validity or optimality claim is accepted as our certificate.
"""
from pathlib import Path
from fractions import Fraction as F
from datetime import datetime, timezone
from collections import Counter
import csv,hashlib,json,time
from .pending_audit import displayed

SOURCE_DIR=Path('results/certified/cci-488-round-1-seed-2727676723/novelty_sources')
AUTHOR_NS=(308,313,319,351,362,378,384)
SHELVES={
 'crt':'equal disks in a right-isosceles triangle, legs 1',
 'ccq':'equal disks in a circular quadrant, radius 1',
 **{f'crc_{k}':f'equal disks in a 1 by {k/1000:g} rectangle' for k in range(100,900,100)},
 'csc':'equal disks in a semicircle, radius 1',
 'csq':'equal disks in a square, side 1',
 'cpt':'equal disks in a regular pentagon, circumradius 1',
 'cxd':'equal disks in a regular 16-gon, circumradius 1',
 'cpd':'equal disks in a regular 15-gon, circumradius 1',
 'chx':'equal disks in a regular hexagon, circumradius 1',
 'scu':'equal spheres in a cube, side 1',
 'ssp':'equal spheres in a sphere, radius 1',
 'hsp4':'equal 4-dimensional balls in the unit 4-ball',
 'hsp5':'equal 5-dimensional balls in the unit 5-ball',
 'hsp6':'equal 6-dimensional balls in the unit 6-ball',
}

def build(root='.'):
    started=time.process_time();root=Path(root);src=root/SOURCE_DIR
    mfile=src/'moki-MANIFEST.csv';vfile=src/'vidigoat-optimization-records-packomania-SUMMARY.tsv'
    mrows=list(csv.DictReader(mfile.open()));vrows=list(csv.DictReader(vfile.open(),delimiter='\t'))
    counts=Counter(x['shelf'] for x in mrows)
    if set(counts)-set(SHELVES):raise ValueError('Unknown manifest shelf requires manual definition review')
    competitors=[]
    for rows,key,label,path,url in [
        (mrows,'shelf','Moki-Julio published bundle',mfile,'https://github.com/Hashirama1337s/moki-julio-circle-packing/blob/main/MANIFEST.csv'),
        (vrows,'category','Vidit Patankar public release',vfile,'https://github.com/vidigoat/optimization-records/blob/main/packomania/SUMMARY.tsv')]:
        for row in rows:
            if row[key]!='csq':continue
            lo,hi=displayed(row['new_radius'])
            if lo<=0:raise ValueError('non-positive source radius')
            competitors.append({'n':int(row['N']),'lower':1/hi,'upper':1/lo,'source':url,'source_path':str(path),'kind':label,'source_quantity':'equal disk radius in a unit-side square','source_radius_display':row['new_radius'],'normalization':'canonical packed radius 1, enclosing square side L=1/rho; square origin can be translated without changing L','independently_certified':False})
    # Explicit required snapshots: missing author data must fail, never silently
    # erase a stronger comparison when regenerating an existing overlay.
    author_dir=root/'reports/lai-source-audit'
    author_readme=author_dir/'ReadMe.txt'
    if 'number of unit circles' not in author_readme.read_text():
        raise ValueError('Original author unit-circle definition missing')
    author_paths=[author_readme]
    for n in AUTHOR_NS:
        path=author_dir/f'{n}_Sol.txt';lines=path.read_text().splitlines()
        count,value=lines[0].split()
        if int(count)!=n or len(lines)!=n+1:
            raise ValueError(f'Unexpected original author solution format: {path}')
        lo,hi=displayed(value);author_paths.append(path)
        competitors.append({'n':n,'lower':lo,'upper':hi,
            'source':f'https://raw.githubusercontent.com/INFORMSJoC/2022.0004/main/results/best_solutions/PECS/{n}_Sol.txt',
            'source_path':str(path),'source_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
            'kind':'original_author_full_precision','source_quantity':'full enclosing square side for unit circles',
            'source_side_display':value,'normalization':'canonical packed radius 1; source header L is full square side, no scale conversion',
            'precision_policy':'source header decimal plus/minus one last displayed unit; exact rational endpoints',
            'independently_certified':False})
    instances=[];catalog=root/'catalog/instances.jsonl'
    for x in map(json.loads,catalog.read_text().splitlines()):
        if x['group'] not in ['B','C']:continue
        out={'id':x['id'],'group':x['group'],'n':x['n'],'objective':x['objective'],'objective_quantity':x['objective_quantity'],'normalization':x['normalization'],'frozen_interval':x['benchmark']['interval'],'stronger_public_reports':[]}
        compatible=x['family']=='circles_in_square' and x.get('radii_mode')=='equal'
        if compatible:
            assert x['objective']=='minimize' and x['objective_quantity']=='container_side'
            candidates=[c for c in competitors if c['n']>=x['n']]
            out['comparison_status']='all compatible same-n and larger-n deletion transfers checked'
            out['compared_public_rows']=len(candidates)
            # Also retain a report that tightens the upper endpoint while its
            # interval overlaps the frozen display (notably csq-308).
            better=[c for c in candidates if c['upper']<F(x['benchmark']['interval']['upper'])]
            for c in sorted(better,key=lambda z:z['upper']):
                out['stronger_public_reports'].append({**{k:str(v) if isinstance(v,F) else v for k,v in c.items()},'objective':'minimize','transfer':'same_n' if c['n']==x['n'] else 'delete_objects',
                    'strictly_better_than_entire_frozen_interval':c['upper']<F(x['benchmark']['interval']['lower']),
                    'tightens_frozen_upper_endpoint':True})
            if candidates:
                best=min(candidates,key=lambda z:z['lower']);out['best_compatible_report']={k:str(v) if isinstance(v,F) else v for k,v in best.items()};out['best_report_also_provably_worse_than_frozen']=best['lower']>F(x['benchmark']['interval']['upper'])
        else:
            out['comparison_status']='no directly compatible manifest family'
            out['compared_public_rows']=0
            out['exclusion_reason']='The bundles contain equal-radius objects. Prescribed radii 1..n and variable-radii maximum-sum objectives are different canonical problems; equal-radius rho is not their objective value. No cross-problem reduction is asserted.'
        terms=[{'kind':'frozen_primary_and_Arena','source':x['benchmark']['source_url'],
                'lower':x['benchmark']['interval']['lower'],'upper':x['benchmark']['interval']['upper']}]
        terms.extend({'kind':c['kind'],'source':c['source'],'lower':c['lower'],'upper':c['upper']}
                     for c in out['stronger_public_reports'])
        choose=min if x['objective']=='minimize' else max
        out['comparison_sources']=terms
        out['strongest_comparison_interval']={
            'lower':str(choose(F(c['lower']) for c in terms)),
            'upper':str(choose(F(c['upper']) for c in terms)),
            'policy':'endpoint-wise minimum for minimizing objectives, maximum for maximizing objectives; keeps all displayed-bound uncertainty, without assuming identical source configurations'}
        instances.append(out)
    source_paths=[mfile,vfile,src/'moki-README.md',src/'moki-SUPERSEDED.csv',src/'vidigoat-optimization-records-README.md']+author_paths
    result={'created_at':datetime.now(timezone.utc).isoformat(),'frozen_catalog_sha256':hashlib.sha256(catalog.read_bytes()).hexdigest(),'scope':'All selected groups B and C; direct family matches plus deletion transfers. Unsupported containers, prescribed-radii and variable-radii problems are not silently mapped.','interval_policy':'Source decimal rho enclosed by [rho-ulp,rho+ulp], exact Fraction arithmetic; canonical L interval [1/(rho+ulp),1/(rho-ulp)]. This encloses a reported display, not a proof of construction admissibility.','definition_evidence':'Moki README table explicitly states csq square side1; certificate-format paragraph states centered unit square. Catalogue definition uses unit packed radius and minimizes container side.','source_counts':dict(counts),'unsupported_manifest_families':[{'shelf':s,'count':counts[s],'definition':SHELVES[s],'reason':'different container or dimension; no selected B/C canonical match'} for s in sorted(counts) if s!='csq'],'sources':[{'path':str(p),'sha256':hashlib.sha256(p.read_bytes()).hexdigest()} for p in source_paths],'instances':instances,'seed_decision':'No strictly stronger compatible public seed exists for selected B/C instances in these bundles. No additional coordinate download performed. Existing primary-source seeds have better published objectives.','audit_cpu_seconds':time.process_time()-started}
    result['bundle_comparison_counts']={'Moki csq':sum(x['shelf']=='csq' for x in mrows),'Vidit csq':sum(x['category']=='csq' for x in vrows)}
    result['author_full_precision_count']=len(AUTHOR_NS)
    result['scope']+=' Seven required original-author PECS snapshots are also compared and retained on every regeneration.'
    result['interval_policy']+=' Author solution headers directly report canonical L, enclosed by [L-ulp,L+ulp]. The best public comparison uses endpoint-wise minima across the frozen and author intervals, not their intersection.'
    result['seed_decision']='No stronger Moki/Vidit seeds were identified. Seven original Lai author coordinate files were recovered later and are retained as uncertified public data; their full-precision objective headers tighten selected B comparisons.'
    (root/'catalog/pending_additional_competitors.json').write_text(json.dumps(result,indent=2)+'\n')
    return result
if __name__=='__main__':
    result=build();print(json.dumps({'instances':len(result['instances']),'stronger':sum(bool(x['stronger_public_reports']) for x in result['instances']),'compatible':sum(x['compared_public_rows']>0 for x in result['instances']),'cpu_seconds':result['audit_cpu_seconds']},indent=2))
