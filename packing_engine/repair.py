"""Exact conservative repair of circle witnesses; independent of numerical search."""
import copy
from fractions import Fraction
from math import isqrt

from .verify import rational, exact_string


def sqrt_upper(value, denominator=10**30):
    """Smallest multiple of 1/denominator whose square is >= exact value."""
    value = rational(value)
    if value < 0 or denominator <= 0:
        raise ValueError('nonnegative radicand and positive denominator required')
    numerator = value.numerator * denominator * denominator
    k = isqrt(numerator // value.denominator)
    if k * k * value.denominator < numerator:
        k += 1
    result = Fraction(k, denominator)
    assert result * result >= value
    return result


def repair_circle_witness(witness, denominator=10**30):
    """Uniformly dilate centers and enlarge container using exact inequalities.

    Object dimensions remain exactly unchanged. Does not optimize or claim a
    benchmark improvement. Returns (repaired witness, exact repair metadata).
    """
    w = copy.deepcopy(witness)
    family = w['family']
    if family not in ('circles_in_circle', 'circles_in_square',
                       'heterogeneous_circles_in_circle', 'heterogeneous_circles_in_square'):
        raise ValueError('only fixed-radius circle families supported')
    circles = [(rational(o['x']), rational(o['y']), rational(o['r'])) for o in w['objects']]
    dilation = Fraction(1)
    for i, (x, y, r) in enumerate(circles):
        for u, v, t in circles[:i]:
            d2 = (x-u)**2 + (y-v)**2
            if d2 == 0:
                raise ValueError('coincident circle centers cannot be repaired by dilation')
            dilation = max(dilation, sqrt_upper((r+t)**2 / d2, denominator))
    circles = [(x*dilation, y*dilation, r) for x, y, r in circles]
    if family.endswith('_circle'):
        key = 'radius'
        size = max(r + sqrt_upper(x*x+y*y, denominator) for x, y, r in circles)
    else:
        key = 'side'
        xlow = min(x-r for x, y, r in circles)
        ylow = min(y-r for x, y, r in circles)
        circles = [(x-xlow, y-ylow, r) for x,y,r in circles]
        size = max(max(x+r,y+r) for x,y,r in circles)
    old = rational(w['container'][key])
    w['container'][key] = exact_string(size)
    for obj, (x,y,r) in zip(w['objects'], circles):
        obj.update(x=exact_string(x), y=exact_string(y), r=exact_string(r))
    w.pop('certified', None)
    return w, {'method': 'exact rational uniform center dilation and outward rational square roots',
               'dilation': exact_string(dilation), 'sqrt_grid_denominator': str(denominator),
               'old_container_size': exact_string(old), 'new_container_size': exact_string(size),
               'container_change': exact_string(size-old)}
