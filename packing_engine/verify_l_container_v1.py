"""Standalone exact checker for unit L-trominoes in a dilated canonical L.

No numerical-engine imports. Container L(S)=[0,2S]^2 minus the open upper-right
notch (S,2S] x (S,2S]. Outer containment plus exact separation from the notch
interior proves containment, including tangency. Canonical object rectangles
have disjoint interiors and exactly cover the unit L.
"""
from __future__ import annotations
import argparse
from fractions import Fraction as F
import hashlib
import json
from pathlib import Path

VERSION='exact-l-container-v1.1'
PARTS=(((0,0),(2,0),(2,1),(0,1)),((0,1),(1,1),(1,2),(0,2)))
OUTLINE=((0,0),(2,0),(2,1),(1,1),(1,2),(0,2))


def rational(value):
    if isinstance(value,bool) or not isinstance(value,(int,str,F)):
        raise ValueError('Exact integer or rational/decimal string required')
    return F(value)


def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def exact_points(value):
    if not isinstance(value,(list,tuple)):
        raise ValueError('Canonical vertices must be an explicit point sequence')
    points=[]
    for point in value:
        if not isinstance(point,(list,tuple)) or len(point)!=2:
            raise ValueError('Each canonical point must have exactly two coordinates')
        points.append(tuple(rational(x) for x in point))
    return tuple(points)


def canonical_geometry(instance):
    """Reject contradictory redundant descriptors instead of silently ignoring them."""
    shape=instance.get('shape',{})
    container=instance.get('container_shape',{})
    if not isinstance(shape,dict) or not isinstance(container,dict):
        raise ValueError('Canonical shape descriptors must be mappings')
    if set(shape)-{'kind','unit','side','canonical_outline','convex_parts'}:
        raise ValueError('Unsupported canonical object geometry metadata')
    if set(container)-{'kind','unit','side','unit_outline','canonical_origin','origin','scale_parameter'}:
        raise ValueError('Unsupported canonical container geometry metadata')
    if shape.get('kind') not in ('l_tromino','L_tromino'):
        raise ValueError('Canonical object must be the unit L')
    if container.get('kind')!='l_tromino':
        raise ValueError('Canonical container must be L-tromino')
    # Check both aliases independently: unit=1 must not hide side=2.
    for descriptor in (shape,container):
        for key in ('unit','side'):
            if key in descriptor and rational(descriptor[key])!=1:
                raise ValueError('Canonical unit side must be 1')
    if 'canonical_outline' in shape and exact_points(shape['canonical_outline'])!=OUTLINE:
        raise ValueError('Declared object outline differs from canonical unit L')
    if 'convex_parts' in shape:
        parts=shape['convex_parts']
        if not isinstance(parts,(list,tuple)) or tuple(exact_points(p) for p in parts)!=PARTS:
            raise ValueError('Declared object decomposition differs from canonical unit L')
    if 'unit_outline' in container and exact_points(container['unit_outline'])!=OUTLINE:
        raise ValueError('Declared container outline differs from canonical unit L')
    for key in ('canonical_origin','origin'):
        if key in container and exact_points([container[key]])!=((0,0),):
            raise ValueError('Canonical container origin must be (0,0)')
    if 'scale_parameter' in container and container['scale_parameter']!='S':
        raise ValueError('Canonical container scale parameter must be S')


def disjoint(a,b):
    """Exact SAT; no tolerance, and boundary contact is allowed."""
    for polygon in (a,b):
        for p,q in zip(polygon,polygon[1:]+polygon[:1]):
            axis=(p[1]-q[1],q[0]-p[0])
            if axis==(0,0):raise ValueError('Degenerate polygon edge')
            ap=[x*axis[0]+y*axis[1] for x,y in a]
            bp=[x*axis[0]+y*axis[1] for x,y in b]
            if max(ap)<=min(bp) or max(bp)<=min(ap):return True
    return False


def transformed(obj):
    if set(obj)-{'x','y','rotation'}:raise ValueError('Unsupported object fields; dimensions cannot be overridden')
    x,y=rational(obj['x']),rational(obj['y']);rotation=obj.get('rotation',{'cos':'1','sin':'0'})
    if set(rotation)!={'cos','sin'}:raise ValueError('Rotation requires exactly cos and sin')
    c,s=rational(rotation['cos']),rational(rotation['sin'])
    if c*c+s*s!=1:raise ValueError('Rotation must be exactly orthogonal')
    return [tuple((x+c*u-s*v,y+s*u+c*v) for u,v in part) for part in PARTS]


def verify_instance(witness,instance):
    checks={'object_count':0,'dimensions':0,'vertex_containments':0,'notch_piece_separations':0,'object_pairs':0,'convex_piece_pairs':0}
    errors=[];objective=None;binding=False
    try:
        if instance['family']!='polygons_in_nonconvex':raise ValueError('Canonical family must be polygons_in_nonconvex')
        canonical_geometry(instance)
        if instance.get('objective')!='minimize' or instance.get('objective_quantity')!='container_side':raise ValueError('Canonical objective must minimize container short side')
        if witness['family']!='polygons_in_nonconvex' or witness.get('shape')!='L_tromino':raise ValueError('Witness family/shape mismatch')
        if isinstance(instance['n'],bool) or not isinstance(instance['n'],int) or instance['n']<1:raise ValueError('Canonical count must be a positive integer')
        if isinstance(witness['n'],bool) or not isinstance(witness['n'],int) or witness['n']<1:raise ValueError('Positive integer count required')
        if witness['n']!=instance['n'] or len(witness['objects'])!=witness['n']:raise ValueError('Object count mismatch')
        checks['object_count']=1
        if set(witness['container'])!={'kind','side'} or witness['container']['kind']!='L_tromino':raise ValueError('Container must specify canonical L_tromino and short side')
        side=rational(witness['container']['side'])
        if side<=0:raise ValueError('Positive container short side required')
        objective=str(side);binding=True
        notch=((side,side),(2*side,side),(2*side,2*side),(side,2*side))
        objects=[]
        for i,obj in enumerate(witness['objects']):
            parts=transformed(obj);checks['dimensions']+=1
            for part in parts:
                for x,y in part:
                    checks['vertex_containments']+=1
                    if not (0<=x<=2*side and 0<=y<=2*side):errors.append(f'Object {i} leaves outer square')
                checks['notch_piece_separations']+=1
                if not disjoint(part,notch):errors.append(f'Object {i} enters forbidden notch')
            objects.append(parts)
        for i,a in enumerate(objects):
            for j,b in enumerate(objects[:i]):
                checks['object_pairs']+=1
                for aa in a:
                    for bb in b:
                        checks['convex_piece_pairs']+=1
                        if not disjoint(aa,bb):errors.append(f'Objects {i},{j} overlap')
    except (ValueError,KeyError,TypeError,ZeroDivisionError,OverflowError) as exc:
        errors.append(str(exc))
    return {'valid':not errors,'canonical_binding_valid':binding,'objective':objective,'objective_quantity':'container_side',
            'objective_name':'container_side','geometric_parameter':'container_short_side',
            'checks':checks,'errors':errors,'checker_version':VERSION,'witness_sha256':digest(witness),
            'canonical_instance_sha256':digest(instance),'instance_sha256':digest(instance),
            'instance_id':instance.get('id') if isinstance(instance,dict) else None,
            'proof':'Exact rational outer containment, notch SAT and exhaustive convex-piece pair SAT; tangency permitted; no tolerance.',
            'novelty_verified':False}


def render_svg(witness,path):
    """Illustrative SVG only; all admissibility decisions use exact checks above."""
    side=rational(witness['container']['side']);width=2*float(side);margin=.03*width
    outline=((0,0),(2,0),(2,1),(1,1),(1,2),(0,2))
    points=lambda values:' '.join(f'{float(x):.14g},{float(y):.14g}' for x,y in values)
    lines=[f'<svg xmlns="http://www.w3.org/2000/svg" width="900" height="900" viewBox="{-margin} {-margin} {width+2*margin} {width+2*margin}">',
           '<rect x="-100000" y="-100000" width="200000" height="200000" fill="white"/>',
           f'<polygon points="{points([(side*x,side*y) for x,y in outline])}" fill="#f4f7fa" stroke="#111" stroke-width="{width/500}"/>']
    for i,obj in enumerate(witness['objects']):
        x,y=rational(obj['x']),rational(obj['y']);rot=obj.get('rotation',{'cos':'1','sin':'0'});c,s=rational(rot['cos']),rational(rot['sin'])
        vertices=[(x+c*u-s*v,y+s*u+c*v) for u,v in outline]
        lines.append(f'<polygon points="{points(vertices)}" fill="hsl({(i*137)%360},55%,72%)" fill-opacity="0.85" stroke="#234" stroke-width="{width/1200}"><title>L-tromino {i+1}</title></polygon>')
    lines.append('</svg>');Path(path).write_text('\n'.join(lines)+'\n')


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('witness');parser.add_argument('--instance',required=True);parser.add_argument('--output');parser.add_argument('--svg')
    args=parser.parse_args();witness=json.loads(Path(args.witness).read_text());result=verify_instance(witness,json.loads(Path(args.instance).read_text()))
    text=json.dumps(result,indent=2)+'\n'
    if args.output:Path(args.output).write_text(text)
    if args.svg and result['valid']:render_svg(witness,args.svg)
    print(text,end='');raise SystemExit(0 if result['valid'] else 1)
