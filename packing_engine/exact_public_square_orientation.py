"""Exact minimum enclosing-square span of a finite rational point set.

For u=(cos(theta),sin(theta)), v=(-sin(theta),cos(theta)), hull-edge
normals modulo pi/2 partition [0,pi/2] into fixed-support intervals.
There f=p.x*cos+p.y*sin and g=q.y*cos-q.x*sin are the two spans.
Any active positive span has second derivative minus itself, hence is
concave and has no interior minimum. A minimum of max(f,g) can occur
only at an interval endpoint or f=g. The crossing direction is exactly
(p.y+q.x,q.y-p.x). Integer cross products order and locate all directions.

Thus exact minimum center-span squared W² is a rational. For equal unit
circles, pair distances force scale >=2/dmin. The globally best full side
under every similarity of the given centers is 2+sqrt(4*W²/dmin²).
No assertion concerns optimality over other point configurations.
"""
from pathlib import Path
from fractions import Fraction as F
from functools import cmp_to_key
from math import gcd,lcm
from datetime import datetime,timezone
import json,hashlib,time
ROOT=Path(__file__).resolve().parents[1]

def cross(a,b):return a[0]*b[1]-a[1]*b[0]
def primitive(v):
 g=gcd(abs(v[0]),abs(v[1]));return (v[0]//g,v[1]//g) if g else None
def quarter(v):
 x,y=v
 if not(x or y):raise ValueError('Zero direction')
 for _ in range(4):
  if x>0 and y>=0:return primitive((x,y))
  x,y=-y,x
 raise AssertionError('Unreachable quadrant normalization')
def hull(points):
 pts=sorted(set(points));out=[]
 if len(pts)<2:raise ValueError('At least two distinct centers required')
 for seq in [pts,pts[::-1]]:
  chain=[]
  for p in seq:
   while len(chain)>=2 and cross((chain[-1][0]-chain[-2][0],chain[-1][1]-chain[-2][1]),(p[0]-chain[-2][0],p[1]-chain[-2][1]))<=0:chain.pop()
   chain.append(p)
  out.extend(chain[:-1])
 return out

def minimum_span_squared(points):
 """Integer points -> exact minimum squared span in integer-grid units."""
 h=hull(points);dirs={(1,0),(0,1)}
 for i,a in enumerate(h):
  b=h[i-1];dirs.add(quarter((-(a[1]-b[1]),a[0]-b[0])))
 ordered=sorted(dirs,key=cmp_to_key(lambda a,b:-1 if cross(a,b)>0 else (1 if cross(a,b)<0 else 0)))
 candidates=set(ordered);intervals=[]
 for left,right in zip(ordered,ordered[1:]):
  interior=(left[0]+right[0],left[1]+right[1]);u,v=interior;f=lambda z:u*z[0]+v*z[1];g=lambda z:-v*z[0]+u*z[1]
  pmax,pmin=max(h,key=f),min(h,key=f);qmax,qmin=max(h,key=g),min(h,key=g)
  p=(pmax[0]-pmin[0],pmax[1]-pmin[1]);q=(qmax[0]-qmin[0],qmax[1]-qmin[1]);z=(p[1]+q[0],q[1]-p[0]);crossing=None
  if z[0]<=0 and z[1]<=0:z=(-z[0],-z[1])
  if (z[0] or z[1]) and z[0]>=0 and z[1]>=0 and cross(left,z)>=0 and cross(z,right)>=0:
   crossing=primitive(z);candidates.add(crossing)
  intervals.append({'left':left,'right':right,'support_p':p,'support_q':q,'crossing':crossing})
 best_num,best_den,best_dir=None,None,None;values=[]
 for u,v in sorted(candidates):
  fs=[u*x+v*y for x,y in h];gs=[-v*x+u*y for x,y in h];span=max(max(fs)-min(fs),max(gs)-min(gs));num=span*span;den=u*u+v*v
  if best_num is None or num*best_den<best_num*den:best_num,best_den,best_dir=num,den,(u,v)
  values.append({'direction':[u,v],'span_dot':str(span),'direction_norm_squared':str(den)})
 return F(best_num,best_den),{'hull':h,'support_intervals':intervals,'candidate_directions':values,'minimum_direction':best_dir}

def tests():
 cases=[('unit_square',[(0,0),(1,0),(1,1),(0,1)],F(1)),('10_by_2_rectangle',[(0,0),(10,0),(10,2),(0,2)],F(72)),('line',[(0,0),(10,0)],F(50)),('rationally_rotated_unit_square_grid5',[(0,0),(3,4),(-1,7),(-4,3)],F(25))]
 for name,pts,expected in cases:
  actual,_=minimum_span_squared(pts);assert actual==expected,(name,actual,expected)
 return [{'name':name,'minimum_span_squared_grid':str(expected),'passed':True} for name,pts,expected in cases]

def run(root=ROOT):
 root=Path(root);started=time.process_time();test_results=tests();inputs=json.loads((root/'results/public_coordinate_audit/summary.json').read_text());records=[];out=root/'results/public_coordinate_exact_orientation';out.mkdir(exist_ok=True)
 for a in inputs['records']:
  if not a['instance_id'].startswith('csq-'):continue
  if time.process_time()-started>2.6:raise RuntimeError('Exact orientation CPU guard; unfinished cases must not be claimed')
  path=root/a['source_path'];raw=path.read_bytes();assert hashlib.sha256(raw).hexdigest()==a['source_sha256'];lines=raw.decode().splitlines();n=int(a['instance_id'].split('-')[1])
  if a['source_kind']=='lai_original':pts=[tuple(map(F,s.split())) for s in lines[1:] if s.strip()]
  else:pts=[tuple(map(F,z[1:3])) for s in lines if (z:=s.split()) and z[0].isdigit()]
  assert len(pts)==n;D=1
  for xy in pts:
   for x in xy:D=lcm(D,x.denominator)
  ints=[(int(x*D),int(y*D)) for x,y in pts];dmin=None;pair=None
  for i,(x,y) in enumerate(ints):
   for j in range(i):
    u,v=ints[j];ds=(x-u)**2+(y-v)**2
    if ds==0:raise ValueError('Coincident public centers')
    if dmin is None or ds<dmin:dmin,pair=ds,[j+1,i+1]
  W2,certificate=minimum_span_squared(ints);T=4*W2/dmin;candidate=F(a['candidate_side']);assert candidate>2;strict=(candidate-2)**2<T
  rec={'instance_id':a['instance_id'],'source_kind':a['source_kind'],'source_path':a['source_path'],'source_sha256':a['source_sha256'],'n':n,'coordinate_grid':str(D),'minimum_pair_squared_grid':str(dmin),'critical_pair_1_based':pair,'minimum_center_span_squared':str(W2/(D*D)),'minimum_center_span_squared_grid':str(W2),'globally_minimal_similarity_side':'2 + sqrt('+str(T)+')','minimal_side_minus_two_squared':str(T),'candidate_side':str(candidate),'candidate_side_minus_two_squared':str((candidate-2)**2),'strict_squared_margin':str(T-(candidate-2)**2),'our_candidate_strictly_beats_every_similarity_of_source_centers':strict,'certificate':certificate,'independently_reviewed':False,'scope':'Equal unit circles only; exact public decimal centers; all rotations/reflections, translations, and feasible uniform center scalings. Not an optimum over different point sets.'}
  q=out/(a['instance_id']+'-'+a['source_kind']+'.json');q.write_text(json.dumps(rec,indent=2)+'\n');records.append({'instance_id':a['instance_id'],'source_kind':a['source_kind'],'certificate_path':str(q.relative_to(root)),'strict':strict,'strict_squared_margin':str(T-(candidate-2)**2),'hull_vertices':len(certificate['hull']),'directions_checked':len(certificate['candidate_directions'])});print(a['instance_id'],a['source_kind'],'strict',strict,'directions',len(certificate['candidate_directions']),flush=True)
 result={'created_at':datetime.now(timezone.utc).isoformat(),'tests':test_results,'records':records,'cpu_seconds':time.process_time()-started,'all_strict':all(x['strict'] for x in records)};(out/'summary.json').write_text(json.dumps(result,indent=2)+'\n');print('CPU',result['cpu_seconds']);return result
if __name__=='__main__':run()
