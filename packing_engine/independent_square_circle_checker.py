#!/usr/bin/env python3
"""Standalone independent integer proof for circles in the origin-anchored square.

Only the standard library is used. Decimal construction is exact; its digits and
exponent are converted to integers before every geometric operation. No packing
engine verifier, geometry helper, numerical tolerance, or Fraction is imported.
Canonical radii are either all 1, or exactly the ordered list 1,2,...,n.
"""
import argparse
from decimal import Decimal,InvalidOperation
import hashlib
import json
import math
from pathlib import Path
import time


def decimal_ratio(value):
    if isinstance(value,bool) or not isinstance(value,(str,int)):
        raise ValueError('Geometry must use exact decimal strings or integers, not JSON floats')
    try:parsed=Decimal(value)
    except InvalidOperation as exc:raise ValueError('Invalid finite decimal') from exc
    if not parsed.is_finite():raise ValueError('Finite decimals required')
    sign,digits,exponent=parsed.as_tuple();numerator=0
    for digit in digits:numerator=10*numerator+digit
    if sign:numerator=-numerator
    if exponent>=0:numerator*=10**exponent;denominator=1
    else:denominator=10**(-exponent)
    divisor=math.gcd(numerator,denominator)
    return numerator//divisor,denominator//divisor


def endpoint_ratio(value):
    if isinstance(value,str) and '/' in value:
        parts=value.split('/')
        if len(parts)!=2:raise ValueError('Invalid rational endpoint')
        a,b=map(int,parts)
        if b==0:raise ValueError('Zero endpoint denominator')
        if b<0:a,b=-a,-b
        g=math.gcd(a,b);return a//g,b//g
    return decimal_ratio(value)


def ratio_string(a,b):
    g=math.gcd(a,b);a//=g;b//=g
    return str(a) if b==1 else f'{a}/{b}'


def check(witness,expected_n,prescribed=False,benchmark_interval=None):
    started=time.process_time()
    if type(expected_n) is not int or expected_n<=0:raise ValueError('Positive fixed canonical count required')
    expected_family='heterogeneous_circles_in_square' if prescribed else 'circles_in_square'
    if witness.get('family')!=expected_family:raise ValueError('Witness family does not match canonical problem')
    if type(witness.get('n')) is not int or witness['n']!=expected_n or len(witness['objects'])!=expected_n:
        raise ValueError('Incorrect declared or actual object count')
    if set(witness['container'])!={'side'}:raise ValueError('Container must be exactly [0,L]^2, specified by side only')
    side=decimal_ratio(witness['container']['side'])
    if side[0]<=0:raise ValueError('Square side must be positive')
    radii=list(range(1,expected_n+1)) if prescribed else [1]*expected_n
    if prescribed:
        supplied=witness.get('prescribed_radii')
        if not isinstance(supplied,list) or len(supplied)!=expected_n or any(decimal_ratio(x)!=(r,1) for x,r in zip(supplied,radii)):
            raise ValueError('Prescribed radii must be exactly 1,2,...,n in canonical object order')
    elif decimal_ratio(witness.get('object_radius','1'))!=(1,1):
        raise ValueError('Equal-circle canonical radius is exactly 1')
    coordinates=[];grid=side[1]
    for i,(obj,radius) in enumerate(zip(witness['objects'],radii)):
        if set(obj)!={'x','y','r'}:raise ValueError('Unsupported circle object fields')
        if decimal_ratio(obj['r'])!=(radius,1):raise ValueError(f'Object {i}: wrong canonical radius')
        x,y=decimal_ratio(obj['x']),decimal_ratio(obj['y'])
        grid=math.lcm(grid,x[1],y[1]);coordinates.append((x,y,radius))
    points=[(x[0]*(grid//x[1]),y[0]*(grid//y[1]),r*grid) for x,y,r in coordinates]
    length=side[0]*(grid//side[1]);minimum_containment=None
    for i,(x,y,r) in enumerate(points):
        slack=min(x-r,y-r,length-x-r,length-y-r)
        if slack<0:raise ValueError(f'Object {i}: square containment violated')
        minimum_containment=slack if minimum_containment is None else min(minimum_containment,slack)
    pairs=0;minimum_pair=None;minimum_pair_indices=None
    for i,(x,y,r) in enumerate(points):
        for j in range(i):
            u,v,s=points[j];dx,dy=x-u,y-v
            slack=dx*dx+dy*dy-(r+s)*(r+s);pairs+=1
            if slack<0:raise ValueError(f'Objects {j},{i}: interior overlap')
            if minimum_pair is None or slack<minimum_pair:minimum_pair,minimum_pair_indices=slack,[j,i]
    assert pairs==expected_n*(expected_n-1)//2
    result={'checker':'independent_square_circle_checker.py','valid':True,'canonical_binding_valid':True,
        'canonical_count':expected_n,'canonical_radii':'1,2,...,n' if prescribed else 'all 1','canonical_container':'[0,L]^2',
        'objective_exact':ratio_string(length,grid),'integer_grid_denominator':str(grid),
        'dimension_checks':expected_n,'containment_checks':expected_n,'pair_checks':pairs,
        'minimum_containment_linear_slack_exact':ratio_string(minimum_containment,grid),
        'minimum_pair_squared_slack_exact':None if minimum_pair is None else ratio_string(minimum_pair,grid*grid),
        'minimum_pair_indices':minimum_pair_indices,
        'witness_sha256':hashlib.sha256(json.dumps(witness,sort_keys=True,separators=(',',':')).encode()).hexdigest(),
        'implementation':'Independent Decimal-digit parsing, integer common grid, exhaustive integer inequalities',
        'novelty_verified':False,'global_optimality_claimed':False}
    if benchmark_interval is not None:
        lo,hi=endpoint_ratio(benchmark_interval['lower']),endpoint_ratio(benchmark_interval['upper'])
        if lo[0]*hi[1]>hi[0]*lo[1]:raise ValueError('Reversed benchmark interval')
        gap=lo[0]*grid-length*lo[1]
        result['comparison']={'strictly_better_than_entire_supplied_interval':gap>0,
            'benchmark_lower':ratio_string(*lo),'benchmark_upper':ratio_string(*hi),
            'improvement_below_lower_endpoint_exact':ratio_string(gap,lo[1]*grid),
            'source_provenance_and_freshness_verified':False}
    result['cpu_seconds']=time.process_time()-started
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('witness');parser.add_argument('--n',type=int,required=True)
    parser.add_argument('--prescribed',action='store_true');parser.add_argument('--benchmark');parser.add_argument('--output')
    args=parser.parse_args()
    try:
        witness=json.loads(Path(args.witness).read_text())
        interval=json.loads(Path(args.benchmark).read_text()) if args.benchmark else None
        result=check(witness,args.n,args.prescribed,interval)
    except (ValueError,KeyError,TypeError) as exc:result={'valid':False,'error':str(exc),'novelty_verified':False}
    text=json.dumps(result,indent=2)+'\n'
    if args.output:Path(args.output).write_text(text)
    else:print(text,end='')
    raise SystemExit(0 if result['valid'] else 1)


if __name__=='__main__':main()
