"""Exact quadratic-interval proof for fixed prescribed-circle public centers.

A complete cover excludes every rotation, translation and non-overlapping
uniform center scale for the retained point set. It does not constrain changed
center geometry and does not prove a global packing optimum.
"""
from fractions import Fraction as F
from pathlib import Path
import argparse,hashlib,json


def read_source(path,kind,n):
    lines=Path(path).read_text().splitlines()
    if kind=='muellan_original':
        assert lines[1]=='#CONTAINER' and lines[2] in ('Square','SquareAA') and lines[6]=='Circle' and int(lines[7])==n
        rows=[line.split() for line in lines[8:] if line.strip()]
        assert [F(row[0]) for row in rows]==list(map(F,range(1,n+1)))
        points=[(F(row[1]),F(row[2])) for row in rows]
    elif kind=='packomania_decimal_centers':
        rows=[line.split() for line in lines if line.split() and line.split()[0].isdigit()]
        assert [int(row[0]) for row in rows]==list(range(1,n+1))
        points=[(F(row[1]),F(row[2])) for row in rows]
    else:raise ValueError('Unknown source kind')
    assert len(points)==n
    return points,list(range(1,n+1))


def required_scale_squared(points,radii):
    maximum=F(0);pair=None
    for i,(x,y) in enumerate(points):
        for j in range(i):
            u,v=points[j];distance=(x-u)**2+(y-v)**2
            if distance<=0:raise ValueError('Coincident centers')
            value=F((radii[i]+radii[j])**2,distance)
            if value>maximum:maximum,pair=value,[j,i]
    return maximum,pair


def quadratic_minimum(coefficients,left,right):
    c,b,a=coefficients
    def value(t):return a*t*t+b*t+c
    values=[value(left),value(right)]
    if a>0:
        vertex=-b/(2*a)
        if left<vertex<right:values.append(value(vertex))
    return min(values)


def quadratics(points,radii,scale,side,axis,i,j):
    dx=points[i][0]-points[j][0];dy=points[i][1]-points[j][1]
    q=(dx,2*dy,-dx) if axis==0 else (dy,-2*dx,-dy)
    offset=F(radii[i]+radii[j])-side
    p=(scale*q[0]+offset,scale*q[1],scale*q[2]+offset)
    return q,p


def check_cover(certificate,source_path):
    assert hashlib.sha256(Path(source_path).read_bytes()).hexdigest()==certificate['source_sha256']
    n=certificate['n'];assert type(n) is int and n>1
    points,radii=read_source(source_path,certificate['source_kind'],n)
    maximum,pair=required_scale_squared(points,radii)
    assert maximum==F(certificate['minimum_scale_squared'])
    scale=F(certificate['scale_lower']);grid=int(certificate['scale_grid']);assert grid>0 and scale>=0
    assert scale*scale<=maximum<(scale+F(1,grid))**2
    side=F(certificate['candidate_side']);assert side>0
    leaves=certificate['cover'];previous=F(0);minimum_gap=None
    for leaf in sorted(leaves,key=lambda x:F(x['left'])):
        a,b=F(leaf['left']),F(leaf['right'])
        assert a==previous and 0<=a<b<=1
        axis=leaf['axis'];i,j=leaf['i'],leaf['j'];assert axis in (0,1) and 0<=i<n and 0<=j<n
        q,p=quadratics(points,radii,scale,side,axis,i,j)
        qmin=quadratic_minimum(q,a,b);pmin=quadratic_minimum(p,a,b)
        assert qmin>=0 and pmin>0
        minimum_gap=pmin/2 if minimum_gap is None else min(minimum_gap,pmin/2)
        previous=b
    complete=previous==1 and not certificate.get('unresolved')
    return {'valid':complete,'complete_orientation_cover':complete,'intervals':len(leaves),
        'scale_lower':str(scale),'minimum_scale_squared':str(maximum),
        'guaranteed_side_gap_lower':str(minimum_gap) if complete else None,
        'source_sha256':certificate['source_sha256'],
        'scope':'All rotations, translations and non-overlapping positive uniform center scales of this exact public prescribed-radius point set only; no claim for changed center geometry or global packing optimality.'}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('certificate');p.add_argument('--source');a=p.parse_args()
    path=Path(a.certificate);certificate=json.loads(path.read_text());source=Path(a.source) if a.source else path.parent/'source.txt'
    result=check_cover(certificate,source);print(json.dumps(result,indent=2));raise SystemExit(0 if result['valid'] else 1)


if __name__=='__main__':main()
