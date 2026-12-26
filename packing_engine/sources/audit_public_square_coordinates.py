"""Derive exact square bounds directly from retained public coordinates.

No optimization: one uniform outward-rational scale repairs all pair distances;
then translate and crop to exact object extents. Independent geometry checker
must validate the saved witnesses. This does not change result classifications.
"""
from pathlib import Path
from fractions import Fraction as F
from decimal import Decimal
from math import isqrt
from datetime import datetime,timezone
import argparse,hashlib,json,time
from ..exact_contraction import finite_decimal
ROOT=Path(__file__).resolve().parents[2]
DEFAULT=['csq-378','csq-308','csq-313','csq-319','csq-351','csq-362','csq-384','csqn-28','csqn-43']

def derive(strings,radii):
    places=max(max(0,-Decimal(v).as_tuple().exponent) for xy in strings for v in xy);D=10**places
    points=[tuple(int(F(v)*D) for v in xy) for xy in strings];best_num=0;best_den=1;pair=None
    for i,(x,y) in enumerate(points):
        for j in range(i):
            u,v=points[j];ds=(x-u)**2+(y-v)**2
            if ds==0:raise ValueError('Coincident published centers cannot be uniformly repaired')
            numerator=(radii[i]+radii[j])**2*D**2
            if numerator*best_den>best_num*ds:best_num,best_den,pair=numerator,ds,[j+1,i+1]
    Q=10**30;q=isqrt(best_num*Q*Q//best_den)
    if q*q*best_den<best_num*Q*Q:q+=1
    assert q*q*best_den>=best_num*Q*Q and (q-1)**2*best_den<best_num*Q*Q
    scale=F(q,Q);centers=[(scale*F(x,D),scale*F(y,D)) for x,y in points]
    left=min(x-r for (x,y),r in zip(centers,radii));right=max(x+r for (x,y),r in zip(centers,radii));bottom=min(y-r for (x,y),r in zip(centers,radii));top=max(y+r for (x,y),r in zip(centers,radii));side=max(right-left,top-bottom)
    lower_scale=F(q-1,Q)
    lower_centers=[(lower_scale*F(x,D),lower_scale*F(y,D)) for x,y in points]
    lower_width=max(x+r for (x,y),r in zip(lower_centers,radii))-min(x-r for (x,y),r in zip(lower_centers,radii))
    lower_height=max(y+r for (x,y),r in zip(lower_centers,radii))-min(y-r for (x,y),r in zip(lower_centers,radii))
    lower_side=max(lower_width,lower_height)
    objects=[{'x':finite_decimal(x-left),'y':finite_decimal(y-bottom),'r':str(r)} for (x,y),r in zip(centers,radii)]
    return side,objects,{'input_coordinate_grid':str(D),'critical_pair_1_based':pair,'maximum_required_scale_squared':str(F(best_num,best_den)),'scale':str(scale),'scale_decimal':finite_decimal(scale),'scale_grid':str(Q),'scale_ceiling_numerator':str(q),'x_extent':str(right-left),'y_extent':str(top-bottom),'x_translation':str(-left),'y_translation':str(-bottom),'minimum_uniform_cropped_side_interval':{'lower':str(lower_side),'upper':str(side)},'proof':'For all pairs t²*dij² >= (ri+rj)². t is the least denominator-10^30 rational not below the required square root. Exact disk extents determine translation and square side; radii are unchanged. The side at lower scale(q-1)/10^30 bounds every admissible uniform transform from below, since each cropped extent is max_ij(t*abs(delta)+ri+rj), monotone for t>=0.'}

def run(ids,root=ROOT):
    root=Path(root);started=time.process_time();out=root/'results/public_coordinate_audit';out.mkdir(exist_ok=True);records=[]
    for ident in ids:
        prefix,ns=ident.split('-');n=int(ns);prescribed=prefix=='csqn';radii=list(range(1,n+1)) if prescribed else [1]*n;sources=[]
        if not prescribed:
            p=root/f'reports/lai-source-audit/{n}_Sol.txt';lines=p.read_text().splitlines();k,h=lines[0].split();assert int(k)==n;sources.append(('lai_original',p,[s.split() for s in lines[1:] if s.strip()],h))
        else:
            p=next((root/'reports/muellan-source-audit').glob(f'csqn{n}_*.pac'));lines=p.read_text().splitlines();assert int(lines[7])==n and lines[6]=='Circle';raw=[s.split() for s in lines[8:] if s.strip()];assert [F(s[0]) for s in raw]==list(map(F,radii));sources.append(('muellan_original',p,[s[1:3] for s in raw],finite_decimal(2*F(lines[4].split()[0]))))
        p=root/f'catalog/raw/{prefix}{n}.txt';raw=[s.split() for s in p.read_text().splitlines() if s.split() and s.split()[0].isdigit()];assert [int(s[0]) for s in raw]==list(range(1,n+1));sources.append(('packomania_decimal_centers',p,[s[1:3] for s in raw],None))
        candidate=next((root/'results/certified').glob(ident+'-round-1-*'));candidate_side=F(json.loads((candidate/'witness.json').read_text())['container']['side'])
        for kind,path,pts,header in sources:
            assert len(pts)==n and all(len(x)==2 for x in pts);side,objects,derivation=derive(pts,radii);w={'family':'heterogeneous_circles_in_square' if prescribed else 'circles_in_square','n':n,'container':{'side':finite_decimal(side)},'objects':objects}
            if prescribed:w['prescribed_radii']=list(map(str,radii))
            else:w['object_radius']='1'
            folder=out/(ident+'-'+kind);folder.mkdir(exist_ok=True);wp=folder/'witness.json';wp.write_text(json.dumps(w,indent=2)+'\n')
            rec={'instance_id':ident,'source_kind':kind,'source_path':str(path.relative_to(root)),'source_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'source_reported_side':header,'derived_side':str(side),'derived_side_decimal':finite_decimal(side),'candidate_side':str(candidate_side),'derived_minus_candidate':str(side-candidate_side),'public_transform_matches_or_beats_candidate':side<=candidate_side,'derivation':derivation,'witness_path':str(wp.relative_to(root)),'witness_sha256':hashlib.sha256(wp.read_bytes()).hexdigest(),'independently_checked':False}
            (folder/'derivation.json').write_text(json.dumps(rec,indent=2)+'\n');records.append(rec);print(ident,kind,'derived_minus_candidate',float(side-candidate_side),flush=True)
    result={'created_at':datetime.now(timezone.utc).isoformat(),'records':records,'cpu_seconds':time.process_time()-started,'scope':'Exact uniform scaling plus recenter/crop of published decimal centers; no optimizer or coordinate perturbations. This does not exhaust all possible transformations or recover unpublished precision.'};(out/'summary.json').write_text(json.dumps(result,indent=2)+'\n');print('CPU',result['cpu_seconds']);return result
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--instances',nargs='+',default=DEFAULT);a=p.parse_args();run(a.instances)
