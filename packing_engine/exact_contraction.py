"""Exact slack removal for an already independently certified unit-circle witness."""
import copy
import hashlib
import json
from fractions import Fraction
from math import isqrt


def finite_decimal(value):
    value=Fraction(value)
    remainder=value.denominator;twos=fives=0
    while remainder%2==0:remainder//=2;twos+=1
    while remainder%5==0:remainder//=5;fives+=1
    if remainder!=1:raise ValueError('Value is not a terminating decimal')
    places=max(twos,fives)
    number=value.numerator*(10**places//value.denominator)
    sign='-' if number<0 else '';digits=str(abs(number)).zfill(places+1)
    return sign+(digits[:-places]+'.'+digits[-places:] if places else digits)


def contract(witness,integer_certificate,precision=30):
    digest=hashlib.sha256(json.dumps(witness,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    if not integer_certificate.get('valid') or integer_certificate['witness_sha256']!=digest:
        raise ValueError('Certificate does not prove this exact witness')
    if witness['family']!='circles_in_circle' or any(Fraction(o['r'])!=1 for o in witness['objects']):
        raise ValueError('Only equal unit circles in an origin-centered circle are supported')
    slack=Fraction(integer_certificate['minimum_pair_squared_slack_exact'])
    target=4/(4+slack)
    denominator=10**precision
    numerator=isqrt(target.numerator*denominator*denominator//target.denominator)
    if numerator*numerator*target.denominator<target.numerator*denominator*denominator:numerator+=1
    factor=Fraction(numerator,denominator)
    if not 0<factor<=1:raise ValueError('No safe contraction available')
    assert factor*factor*(4+slack)>=4
    result=copy.deepcopy(witness)
    for obj in result['objects']:
        obj['x']=finite_decimal(Fraction(obj['x'])*factor)
        obj['y']=finite_decimal(Fraction(obj['y'])*factor)
    old_radius=Fraction(witness['container']['radius'])
    new_radius=1+factor*(old_radius-1)
    result['container']['radius']=finite_decimal(new_radius)
    proof={'parent_witness_sha256':digest,'factor':str(factor),'previous_radius':str(old_radius),
        'new_radius':str(new_radius),'radius_reduction':str(old_radius-new_radius),
        'minimum_original_pair_squared_distance':str(4+slack),
        'separation_argument':'lambda^2 times every original squared pair distance is at least 4',
        'containment_argument':'||lambda*x_i|| <= lambda*(R-1) = R_new-1',
        'warning':'Independently recheck the resulting witness; this derivation does not establish novelty.'}
    return result,proof
