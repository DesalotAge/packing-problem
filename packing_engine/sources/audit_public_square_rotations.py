"""Bounded finite-point square fits; exact rational rotations, then safe repair.

Float hull-support breakpoint enumeration proposes angles only. It does not
prove the globally optimal orientation. Result witnesses are exact decimals.
"""
from pathlib import Path
from fractions import Fraction as F
from decimal import Decimal
from math import atan2,cos,sin,tan,pi
from datetime import datetime,timezone
import json,time,hashlib
from .audit_public_square_coordinates import derive
from ..exact_contraction import finite_decimal
ROOT=Path(__file__).resolve().parents[2]

def hull(points):
 pts=sorted(set(points));out=[]
 for seq in [pts,pts[::-1]]:
  part=[]
  for p in seq:
   while len(part)>=2 and (part[-1][0]-part[-2][0])*(p[1]-part[-2][1])-(part[-1][1]-part[-2][1])*(p[0]-part[-2][0])<=0:part.pop()
   part.append(p)
  out.extend(part[:-1])
 return out

def propose(objects):
 places=max(max(0,-Decimal(o[k]).as_tuple().exponent) for o in objects for k in ['x','y']);D=10**places
 h=hull([(int(F(o['x'])*D),int(F(o['y'])*D)) for o in objects]);pts=[(float(F(x,D)),float(F(y,D))) for x,y in h];quarter=pi/2
 breaks={0.,quarter}
 for i,(x,y) in enumerate(h):
  u,v=h[i-1];breaks.add(atan2(x-u,y-v)%quarter)
 angles=sorted(breaks);candidates=set(angles)
 def admissible(z,left,right):
  z%=pi
  if left<z<right:candidates.add(z)
 for left,right in zip(angles,angles[1:]):
  mid=(left+right)/2;c,s=cos(mid),sin(mid)
  xmax=max(pts,key=lambda p:c*p[0]-s*p[1]);xmin=min(pts,key=lambda p:c*p[0]-s*p[1]);ymax=max(pts,key=lambda p:s*p[0]+c*p[1]);ymin=min(pts,key=lambda p:s*p[0]+c*p[1]);A=xmax[0]-xmin[0];B=-(xmax[1]-xmin[1]);C=ymax[1]-ymin[1];E=ymax[0]-ymin[0]
  admissible(atan2(-(A-C),B-E),left,right);admissible(atan2(B,A),left,right);admissible(atan2(E,C),left,right)
 def side(theta):
  c,s=cos(theta),sin(theta);xs=[c*x-s*y for x,y in pts];ys=[s*x+c*y for x,y in pts];return max(max(xs)-min(xs),max(ys)-min(ys))+2
 ranked=sorted((side(theta),theta) for theta in candidates)
 return ranked,{'hull_vertices':len(h),'support_breakpoints':len(angles),'angles_evaluated':len(candidates),'method':'floating hull support breakpoints, width-height crossings, and stationary candidates; exact hull combinatorics, floating angles and ranking; not a proof of global orientation optimality'}

def run(root=ROOT):
 root=Path(root);start=time.process_time();source=json.loads((root/'results/public_coordinate_audit/summary.json').read_text());out=root/'results/public_coordinate_rotation_audit';out.mkdir(exist_ok=True);records=[]
 for a in source['records']:
  if not a['instance_id'].startswith('csq-'):continue
  if time.process_time()-start>2.5:raise RuntimeError('Rotation diagnostic CPU guard reached before completion; keep existing artifacts and report partial audit')
  wp=root/a['witness_path'];w=json.loads(wp.read_text());ranked,meta=propose(w['objects']);approx,theta=ranked[0]
  # Tangent-half-angle parametrization is exactly orthogonal, independent of
  # how accurately the float proposal approximates the desired angle.
  u=F(str(tan(theta/2)));c=(1-u*u)/(1+u*u);s=2*u/(1+u*u);assert c*c+s*s==1;grid=10**40
  rotated=[]
  for o in w['objects']:
   x,y=F(o['x']),F(o['y']);pair=[]
   for v in [c*x-s*y,s*x+c*y]:
    numerator=v.numerator*grid;den=v.denominator;q=(2*numerator+den)//(2*den);pair.append(finite_decimal(F(q,grid)))
   rotated.append(pair)
  side,objects,repair=derive(rotated,[1]*w['n']);new={'family':'circles_in_square','n':w['n'],'object_radius':'1','container':{'side':finite_decimal(side)},'objects':objects}
  folder=out/(a['instance_id']+'-'+a['source_kind']);folder.mkdir(exist_ok=True);nw=folder/'witness.json';nw.write_text(json.dumps(new,indent=2)+'\n');record={'instance_id':a['instance_id'],'source_kind':a['source_kind'],'input_witness':a['witness_path'],'input_sha256':hashlib.sha256(wp.read_bytes()).hexdigest(),'proposal':meta,'float_angle_radians':theta,'float_side_estimate':approx,'rational_rotation':{'half_angle_tangent':str(u),'cos':str(c),'sin':str(s),'proof':'c²+s²=1 exactly; determinant1'},'coordinate_rounding_grid':str(grid),'rounding_bound_per_coordinate':str(F(1,2*grid)),'post_rounding_exact_repair':repair,'derived_side':str(side),'derived_side_decimal':finite_decimal(side),'candidate_side':a['candidate_side'],'derived_minus_candidate':str(side-F(a['candidate_side'])),'public_rigid_fit_matches_or_beats_candidate':side<=F(a['candidate_side']),'witness_path':str(nw.relative_to(root)),'witness_sha256':hashlib.sha256(nw.read_bytes()).hexdigest(),'independently_checked':False,'global_orientation_optimality_proved':False};(folder/'rotation.json').write_text(json.dumps(record,indent=2)+'\n');records.append(record);print(a['instance_id'],a['source_kind'],'angle',theta,'gap',float(side-F(a['candidate_side'])),flush=True)
 result={'created_at':datetime.now(timezone.utc).isoformat(),'records':records,'cpu_seconds':time.process_time()-start,'scope':'Rigid orientation candidates of exact repaired public equal-circle point sets, followed by bounded decimal rounding and exact uniform pair repair/crop. No new topology search; float proposal stage is not globally certified.'};(out/'summary.json').write_text(json.dumps(result,indent=2)+'\n');print('CPU',result['cpu_seconds']);return result
if __name__=='__main__':run()
