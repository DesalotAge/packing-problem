#!/usr/bin/env python3
"""Independent integer-only certificate checker for 488 unit disks in a disk.

This program imports no Packing Discovery Engine modules and uses neither
floating-point geometry nor fractions.Fraction. All coordinates are parsed as
exact finite decimal numbers, scaled onto one integer grid, and checked by
exhaustive integer squared-distance inequalities. It proves feasibility and
optional strict separation from supplied benchmark interval endpoints. It does
not verify source provenance, freshness, novelty, or global optimality.
"""
import argparse
import hashlib
import json
import math
import re
import time
from pathlib import Path

EXPECTED_N = 488
DECIMAL = re.compile(r'^([+-]?)(?:(\d+)(?:\.(\d*))?|\.(\d+))(?:[eE]([+-]?\d+))?$')


def decimal_ratio(value):
    if isinstance(value,bool) or not isinstance(value,(str,int)):
        raise ValueError('Exact decimal string or integer required; JSON floats forbidden')
    m=DECIMAL.fullmatch(str(value))
    if not m:
        raise ValueError('Not a finite decimal: '+str(value))
    sign,whole,fraction,leading_fraction,exponent=m.groups()
    whole=whole or '0'; fraction=leading_fraction if leading_fraction is not None else (fraction or '')
    digits=int(whole+fraction)
    if sign=='-':digits=-digits
    scale=len(fraction)-int(exponent or 0)
    numerator,denominator=(digits,10**scale) if scale>=0 else (digits*10**(-scale),1)
    divisor=math.gcd(numerator,denominator)
    return numerator//divisor,denominator//divisor


def rational_ratio(value):
    text=str(value)
    if '/' not in text:return decimal_ratio(value)
    numerator,denominator=text.split('/')
    if not re.fullmatch(r'[+-]?\d+',numerator) or not re.fullmatch(r'[+-]?\d+',denominator):
        raise ValueError('Invalid rational endpoint')
    numerator,denominator=int(numerator),int(denominator)
    if denominator==0:raise ValueError('Zero rational denominator')
    if denominator<0:numerator,denominator=-numerator,-denominator
    d=math.gcd(numerator,denominator)
    return numerator//d,denominator//d


def ratio_string(numerator,denominator):
    d=math.gcd(numerator,denominator); numerator//=d; denominator//=d
    return str(numerator) if denominator==1 else f'{numerator}/{denominator}'


def check(witness, benchmark_interval=None, expected_n=EXPECTED_N):
    started=time.process_time()
    if witness.get('family')!='circles_in_circle':raise ValueError('Expected circles_in_circle')
    if type(witness.get('n')) is not int or witness['n']!=expected_n:raise ValueError('Incorrect object count declaration')
    if len(witness['objects'])!=expected_n:raise ValueError('Incorrect number of explicit disks')
    if decimal_ratio(witness.get('object_radius','1'))!=(1,1):raise ValueError('Canonical radius must equal exactly 1')
    if set(witness['container'])!={'radius'}:raise ValueError('Container must be the origin-centered disk specified only by radius')
    radius=decimal_ratio(witness['container']['radius'])
    if radius[0]<=0:raise ValueError('Positive container radius required')
    coordinates=[];denominator=radius[1]
    for i,obj in enumerate(witness['objects']):
        if set(obj)!={'x','y','r'}:raise ValueError(f'Unsupported object fields at index {i}')
        if decimal_ratio(obj['r'])!=(1,1):raise ValueError(f'Object {i} is not a unit-radius disk')
        x,y=decimal_ratio(obj['x']),decimal_ratio(obj['y'])
        coordinates.append((x,y))
        denominator=math.lcm(denominator,x[1],y[1])
    grid=[(x[0]*(denominator//x[1]),y[0]*(denominator//y[1])) for x,y in coordinates]
    radius_grid=radius[0]*(denominator//radius[1])
    if radius_grid<denominator:raise ValueError('Container is smaller than a unit disk')
    containment_limit=(radius_grid-denominator)**2
    pair_limit=4*denominator*denominator
    min_containment=None;min_pair=None;min_pair_indices=None
    for i,(x,y) in enumerate(grid):
        slack=containment_limit-x*x-y*y
        if slack<0:raise ValueError(f'Object {i} escapes the circle container')
        min_containment=slack if min_containment is None else min(min_containment,slack)
    pairs=0
    for i,(x,y) in enumerate(grid):
        for j in range(i):
            u,v=grid[j];dx,dy=x-u,y-v
            slack=dx*dx+dy*dy-pair_limit
            pairs+=1
            if slack<0:raise ValueError(f'Objects {j} and {i} have overlapping interiors')
            if min_pair is None or slack<min_pair:min_pair,min_pair_indices=slack,[j,i]
    assert pairs==expected_n*(expected_n-1)//2
    result={'checker':'independent_circle_checker.py','implementation':'independent decimal parser and integer-scaled exhaustive inequalities',
            'valid':True,'n':expected_n,'object_radius_exact':'1','container_center':['0','0'],
            'objective_exact':ratio_string(radius_grid,denominator),'grid_denominator':str(denominator),
            'containment_checks':expected_n,'pair_checks':pairs,
            'minimum_containment_squared_slack_exact':ratio_string(min_containment,denominator**2),
            'minimum_pair_squared_slack_exact':ratio_string(min_pair,denominator**2),
            'minimum_pair_indices':min_pair_indices,
            'witness_sha256':hashlib.sha256(json.dumps(witness,sort_keys=True,separators=(',',':')).encode()).hexdigest(),
            'novelty_verified':False,'global_optimality_claimed':False}
    if benchmark_interval is not None:
        lo,hi=rational_ratio(benchmark_interval['lower']),rational_ratio(benchmark_interval['upper'])
        if lo[0]*hi[1]>hi[0]*lo[1]:raise ValueError('Reversed benchmark interval')
        better=radius_grid*lo[1]<lo[0]*denominator
        gain_num=lo[0]*denominator-radius_grid*lo[1]
        result['benchmark_comparison']={'sense':'minimize','lower':ratio_string(*lo),'upper':ratio_string(*hi),
            'strictly_better_than_entire_supplied_interval':better,
            'improvement_below_lower_endpoint_exact':ratio_string(gain_num,lo[1]*denominator),
            'source_provenance_and_freshness_verified':False}
    result['cpu_seconds']=time.process_time()-started
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('witness');parser.add_argument('--benchmark',help='JSON benchmark interval with lower and upper endpoints')
    parser.add_argument('--output');args=parser.parse_args()
    try:
        witness=json.loads(Path(args.witness).read_text())
        interval=json.loads(Path(args.benchmark).read_text()) if args.benchmark else None
        result=check(witness,interval)
    except (ValueError,KeyError,TypeError) as exc:
        result={'valid':False,'error':str(exc),'novelty_verified':False}
    text=json.dumps(result,indent=2)+'\n'
    if args.output:Path(args.output).write_text(text)
    else:print(text,end='')
    raise SystemExit(0 if result['valid'] else 1)


if __name__=='__main__':main()
