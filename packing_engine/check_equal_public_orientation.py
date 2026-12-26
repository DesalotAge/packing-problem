"""Independent exact checker for fixed equal-circle public point-set similarity bounds.

It verifies support vectors directly against every source point at both interval
endpoints. Linear inequalities then prove their validity throughout each cone;
no convex-hull implementation or floating-point geometry is trusted. Within a
cone, each positive span is concave as a function of orientation. Splitting at
the unique possible span crossing leaves a single active concave span, whose
minimum lies at an endpoint. This certifies all orientations, not other center
configurations. Reflections are covered by square reflection symmetry.
"""
from fractions import Fraction as F
from pathlib import Path
from math import lcm,gcd
import argparse,hashlib,json


def cross(a,b):return a[0]*b[1]-a[1]*b[0]
def dot(a,b):return a[0]*b[0]+a[1]*b[1]
def perp(a):return (-a[1],a[0])
def primitive(a):
    g=gcd(abs(a[0]),abs(a[1]));assert g
    return a[0]//g,a[1]//g

def minimum_from_cover(points,intervals):
    assert len(points)>1 and intervals
    previous=(1,0);directions={previous,(0,1)}
    for interval in intervals:
        left=tuple(interval['left']);right=tuple(interval['right'])
        assert all(type(x) is int and x>=0 for x in left+right)
        assert left==previous and cross(left,right)>0
        assert primitive(left)==left and primitive(right)==right
        interior=tuple(a+b for a,b in zip(left,right));supports=[]
        for axis,key in [(0,'support_p'),(1,'support_q')]:
            direction=interior if axis==0 else perp(interior)
            hi=max(points,key=lambda p:dot(direction,p));lo=min(points,key=lambda p:dot(direction,p))
            support=(hi[0]-lo[0],hi[1]-lo[1]);assert support==tuple(interval[key])
            for endpoint in (left,right):
                d=endpoint if axis==0 else perp(endpoint)
                # The SAME actual pair must remain extremal at both ends.
                assert dot(d,hi)==max(dot(d,p) for p in points)
                assert dot(d,lo)==min(dot(d,p) for p in points)
            supports.append(support)
        p,q=supports;z=(p[1]+q[0],q[1]-p[0])
        if z[0]<=0 and z[1]<=0:z=(-z[0],-z[1])
        if z!=(0,0) and z[0]>=0 and z[1]>=0 and cross(left,z)>=0 and cross(z,right)>=0:
            directions.add(primitive(z))
        directions.add(left);directions.add(right);previous=right
    assert previous==(0,1)
    values=[]
    for direction in directions:
        spans=[]
        for d in (direction,perp(direction)):
            projections=[dot(d,p) for p in points];spans.append(max(projections)-min(projections))
        values.append(F(max(spans)**2,dot(direction,direction)))
    return min(values),len(directions)


def check(certificate,source_path,expected_candidate=None):
    raw=Path(source_path).read_bytes();assert hashlib.sha256(raw).hexdigest()==certificate['source_sha256']
    lines=raw.decode().splitlines();n=certificate['n'];assert type(n) is int and n>1
    if certificate['source_kind']=='lai_original':
        points=[tuple(map(F,line.split())) for line in lines[1:] if line.strip()]
        assert all(len(p)==2 for p in points)
    elif certificate['source_kind']=='packomania_decimal_centers':
        rows=[line.split() for line in lines if line.split() and line.split()[0].isdigit()]
        assert [int(row[0]) for row in rows]==list(range(1,n+1))
        points=[tuple(map(F,row[1:3])) for row in rows]
    else:raise ValueError('Unknown source kind')
    assert len(points)==n
    grid=lcm(*(z.denominator for p in points for z in p));assert grid==int(certificate['coordinate_grid'])
    points=[tuple(int(z*grid) for z in p) for p in points]
    dmin=min((a[0]-b[0])**2+(a[1]-b[1])**2 for i,a in enumerate(points) for b in points[:i])
    assert dmin>0 and dmin==int(certificate['minimum_pair_squared_grid'])
    w2,count=minimum_from_cover(points,certificate['certificate']['support_intervals'])
    assert w2==F(certificate['minimum_center_span_squared_grid'])
    threshold=4*w2/dmin;candidate=F(certificate['candidate_side']);assert candidate>2
    if expected_candidate is not None:assert candidate==F(expected_candidate)
    assert threshold==F(certificate['minimal_side_minus_two_squared'])
    margin=threshold-(candidate-2)**2;assert margin>0 and margin==F(certificate['strict_squared_margin'])
    return {'valid':True,'source_sha256':certificate['source_sha256'],'n':n,
      'candidate_side':str(candidate),'minimum_center_span_squared_grid':str(w2),
      'minimum_pair_squared_grid':str(dmin),'minimal_side_minus_two_squared':str(threshold),
      'strict_squared_margin':str(margin),'independently_recomputed_directions':count,
      'scope':'Every rotation, reflection, translation and feasible uniform center scale of this exact equal-unit-circle point set; no changed center geometry or global packing optimality.'}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('certificate');p.add_argument('--source',required=True);p.add_argument('--candidate-side');a=p.parse_args()
    print(json.dumps(check(json.loads(Path(a.certificate).read_text()),a.source,a.candidate_side),indent=2))
if __name__=='__main__':main()
