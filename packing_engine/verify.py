"""Independent exact admissibility checker. No optimizer imports or floating tolerances.

All supplied numbers are integers or strings parsed by fractions.Fraction. JSON
floating-point numbers are deliberately rejected. Passing this checker proves
only the precisely stated witness geometry, never novelty or global optimality.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from fractions import Fraction
from pathlib import Path
from typing import Any

VERSION = "1.1"


def rational(value: Any) -> Fraction:
    if isinstance(value, bool) or not isinstance(value, (int, str, Fraction)):
        raise ValueError("geometry numbers must be integer or exact rational/decimal strings")
    return Fraction(value)


def exact_string(value: Fraction) -> str:
    return str(value.numerator) if value.denominator == 1 else f"{value.numerator}/{value.denominator}"


def _point(x, y):
    return rational(x), rational(y)


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1]


def _sub(a, b):
    return a[0] - b[0], a[1] - b[1]


def _convex_interior_disjoint(a, b):
    """Exact SAT for full-dimensional convex polygons; touching is permitted."""
    for poly in (a, b):
        for p, q in zip(poly, poly[1:] + poly[:1]):
            edge = _sub(q, p)
            axis = (-edge[1], edge[0])
            aproj = [_dot(x, axis) for x in a]
            bproj = [_dot(x, axis) for x in b]
            if max(aproj) <= min(bproj) or max(bproj) <= min(aproj):
                return True
    return False


# Each piece is counterclockwise, convex and full dimensional. The disjoint
# interiors of the listed pieces exactly cover the specified canonical shape.
SHAPES = {
    "unit_square": [[(0, 0), (1, 0), (1, 1), (0, 1)]],
    "domino": [[(0, 0), (2, 0), (2, 1), (0, 1)]],
    "right_isosceles_triangle": [[(0, 0), (1, 0), (0, 1)]],
    "L_tromino": [
        [(0, 0), (2, 0), (2, 1), (0, 1)],
        [(0, 1), (1, 1), (1, 2), (0, 2)],
    ],
}


def _transformed_shape(shape, obj):
    x, y = _point(obj["x"], obj["y"])
    rot = obj.get("rotation", {"cos": "1", "sin": "0"})
    c, s = rational(rot["cos"]), rational(rot["sin"])
    if c * c + s * s != 1:
        raise ValueError("rotation is not exactly orthogonal: cos^2+sin^2 != 1")
    if any(key in obj for key in ("angle", "angle_degrees", "angle_radians", "theta", "vertices", "scale")):
        raise ValueError("use exact rational rotation only; per-object vertices, angles and scaling are forbidden")
    return [[(x + c * u - s * v, y + s * u + c * v) for u, v in piece]
            for piece in SHAPES[shape]]


def _circle_check(w, errors, checks):
    objects = w["objects"]
    family = w["family"]
    equal = family in ("circles_in_circle", "circles_in_square")
    variable = family == "variable_circles_in_square"
    square = family.endswith("_square")
    container = w["container"]
    size = rational(container["side" if square else "radius"])
    if size <= 0:
        raise ValueError("container size must be positive")
    if "center" in container:
        raise ValueError("circle container center is fixed at origin; explicit center is unsupported")
    common_radius = rational(w.get("object_radius", "1"))
    prescribed = w.get("prescribed_radii")
    if not equal and not variable and prescribed is None:
        raise ValueError("heterogeneous circles require canonical prescribed_radii")
    if prescribed is not None and len(prescribed) != len(objects):
        raise ValueError("prescribed_radii count mismatch")
    circles = []
    for i, obj in enumerate(objects):
        x, y, r = rational(obj["x"]), rational(obj["y"]), rational(obj["r"])
        if "rotation" in obj or "scale" in obj:
            raise ValueError("circle objects must use x, y, r coordinates")
        if r < 0 or (r == 0 and not variable):
            errors.append(f"object {i}: radius must be positive (nonnegative for variable radii)")
        target = rational(prescribed[i]) if prescribed is not None else common_radius
        if not variable and (r != target or (equal and r != common_radius)):
            errors.append(f"object {i}: radius differs from canonical prescribed radius")
        if square:
            contained = r <= x <= size - r and r <= y <= size - r
        else:
            contained = size >= r and x * x + y * y <= (size - r) ** 2
        checks["containment"] += 1
        checks["dimensions"] += 1
        if not contained:
            errors.append(f"object {i}: outside container")
        circles.append((x, y, r))
    # Exhaustive all-pairs verification intentionally independent of any neighbor
    # graph used by a search algorithm.
    for i, (x, y, r) in enumerate(circles):
        for j in range(i):
            u, v, t = circles[j]
            checks["object_pairs"] += 1
            if (x - u) ** 2 + (y - v) ** 2 < (r + t) ** 2:
                errors.append(f"objects {j},{i}: interior overlap")
    if variable:
        if size != 1:
            errors.append("variable-radii problem requires unit square container")
        return sum(c[2] for c in circles), "sum_radii"
    return size, "container_side" if square else "container_radius"


def _polygon_check(w, errors, checks):
    family = w["family"]
    shape = w.get("shape", "unit_square" if family == "squares_in_square" else None)
    if shape not in SHAPES:
        raise ValueError("unsupported canonical shape; regular algebraic polygons are not approximated")
    if family == "squares_in_square" and shape != "unit_square":
        raise ValueError("squares_in_square requires canonical unit_square")
    square = family.endswith("_square")
    size = rational(w["container"]["side" if square else "radius"])
    if size <= 0:
        raise ValueError("container size must be positive")
    shapes = []
    for i, obj in enumerate(w["objects"]):
        pieces = _transformed_shape(shape, obj)
        for poly in pieces:
            for x, y in poly:
                if square:
                    contained = 0 <= x <= size and 0 <= y <= size
                else:
                    contained = x * x + y * y <= size * size
                checks["containment"] += 1
                if not contained:
                    errors.append(f"object {i}: vertex outside container")
        checks["dimensions"] += 1
        shapes.append(pieces)
    for i, pieces in enumerate(shapes):
        for j in range(i):
            checks["object_pairs"] += 1
            if any(not _convex_interior_disjoint(a, b) for a in pieces for b in shapes[j]):
                errors.append(f"objects {j},{i}: interior overlap")
    return size, "container_side" if square else "container_radius"


class _Interval:
    """Closed rational interval; every arithmetic operation encloses exact values."""
    __slots__ = ('lo', 'hi')

    def __init__(self, lo, hi=None):
        self.lo = rational(lo)
        self.hi = self.lo if hi is None else rational(hi)
        if self.lo > self.hi:
            raise ValueError('reversed interval')

    def __add__(self, other):
        other = _ival(other)
        return _Interval(self.lo + other.lo, self.hi + other.hi)

    __radd__ = __add__

    def __neg__(self):
        return _Interval(-self.hi, -self.lo)

    def __sub__(self, other):
        return self + (-_ival(other))

    def __rsub__(self, other):
        return _ival(other) + (-self)

    def __mul__(self, other):
        other = _ival(other)
        products = [self.lo*other.lo, self.lo*other.hi, self.hi*other.lo, self.hi*other.hi]
        return _Interval(min(products), max(products))

    __rmul__ = __mul__

    def __truediv__(self, other):
        other = _ival(other)
        if other.lo <= 0 <= other.hi:
            raise ValueError('interval division includes zero')
        return self * _Interval(1/other.hi, 1/other.lo)

    def square(self):
        if self.lo >= 0:
            return _Interval(self.lo*self.lo, self.hi*self.hi)
        if self.hi <= 0:
            return _Interval(self.hi*self.hi, self.lo*self.lo)
        return _Interval(0, max(self.lo*self.lo, self.hi*self.hi))


def _ival(value):
    return value if isinstance(value, _Interval) else _Interval(value)


def _isqrt_interval(value, digits=50):
    from math import isqrt
    value = _ival(value)
    if value.lo < 0:
        raise ValueError('negative radical interval')
    q = 10**digits
    low = isqrt(value.lo.numerator*q*q // value.lo.denominator)
    high = isqrt(value.hi.numerator*q*q // value.hi.denominator)
    if high*high*value.hi.denominator < value.hi.numerator*q*q:
        high += 1
    return _Interval(Fraction(low,q), Fraction(high,q))


def _regular_vertices(sides):
    """Unit-edge CCW regular polygon, first vertex on positive x axis.

    Closed radicals define exact algebraic vertices. The returned intervals
    merely enclose those vertices; they do not replace the exact shapes.
    """
    z, one = _Interval(0), _Interval(1)
    sqrt2, sqrt3, sqrt5 = (_isqrt_interval(k) for k in (2,3,5))
    if sides == 3:
        radius = sqrt3/3
        return [(radius,z), (-radius/2,_Interval('1/2')), (-radius/2,_Interval('-1/2'))]
    if sides == 4:
        radius = sqrt2/2
        return [(radius,z),(z,radius),(-radius,z),(z,-radius)]
    if sides == 5:
        radius = _isqrt_interval((5+sqrt5)/10)
        c1, c2 = (sqrt5-1)/4, -(sqrt5+1)/4
        s1, s2 = _isqrt_interval(10+2*sqrt5)/4, _isqrt_interval(10-2*sqrt5)/4
        unit = [(one,z),(c1,s1),(c2,s2),(c2,-s2),(c1,-s1)]
        return [(radius*x,radius*y) for x,y in unit]
    if sides == 6:
        h = sqrt3/2
        return [(one,z),(_Interval('1/2'),h),(_Interval('-1/2'),h),(-one,z),(_Interval('-1/2'),-h),(_Interval('1/2'),-h)]
    if sides == 8:
        radius = _isqrt_interval((2+sqrt2)/2)
        h = sqrt2/2
        unit = [(one,z),(h,h),(z,one),(-h,h),(-one,z),(-h,-h),(z,-one),(h,-h)]
        return [(radius*x,radius*y) for x,y in unit]
    raise ValueError('unsupported regular polygon side count')


def _interval_shape(shape, obj):
    if isinstance(shape, dict):
        if shape.get('kind') != 'regular_polygon' or rational(shape.get('side','1')) != 1:
            raise ValueError('regular polygon must have canonical side 1')
        pieces = [_regular_vertices(shape['sides'])]
    elif shape in SHAPES:
        pieces = [[(_Interval(x),_Interval(y)) for x,y in piece] for piece in SHAPES[shape]]
    else:
        raise ValueError('unsupported interval polygon shape')
    x, y = _point(obj['x'], obj['y'])
    rot = obj.get('rotation', {'cos':'1','sin':'0'})
    c, s = rational(rot['cos']), rational(rot['sin'])
    if c*c+s*s != 1:
        raise ValueError('rotation is not exactly orthogonal')
    if any(key in obj for key in ('angle','angle_degrees','angle_radians','theta','vertices','scale')):
        raise ValueError('interval polygons require exact rational rotation')
    return [[(x+c*u-s*v,y+s*u+c*v) for u,v in piece] for piece in pieces]


def _interval_dot(a,b):
    return a[0]*b[0]+a[1]*b[1]


def _interval_bbox_disjoint(a,b):
    return any(max(p[k].hi for p in a) <= min(p[k].lo for p in b)
               or max(p[k].hi for p in b) <= min(p[k].lo for p in a) for k in (0,1))


def _interval_sat_disjoint(a,b):
    if _interval_bbox_disjoint(a,b):
        return True
    for poly in (a,b):
        for p,q in zip(poly,poly[1:]+poly[:1]):
            edge = (q[0]-p[0],q[1]-p[1])
            axis = (-edge[1],edge[0])
            aa,bb = [_interval_dot(x,axis) for x in a],[_interval_dot(x,axis) for x in b]
            if max(t.hi for t in aa) <= min(t.lo for t in bb) or max(t.hi for t in bb) <= min(t.lo for t in aa):
                return True
    return False


def _interval_polygon_check(w,errors,checks):
    family = w['family']
    shape = w.get('shape','unit_square' if family=='squares_in_square' else None)
    if family == 'squares_in_square' and shape != 'unit_square':
        if not isinstance(shape,dict) or shape.get('kind') != 'regular_polygon' or shape.get('sides') != 4:
            raise ValueError('squares_in_square requires unit squares')
    circle = family.endswith('_circle')
    square = family.endswith('_square')
    size = rational(w['container']['radius' if circle else 'side'])
    if size <= 0:
        raise ValueError('container size must be positive')
    container = None if circle or square else [(size*x,size*y) for x,y in _regular_vertices(w['container']['sides'])]
    shapes=[]
    for i,obj in enumerate(w['objects']):
        pieces = _interval_shape(shape,obj)
        for poly in pieces:
            for x,y in poly:
                if circle:
                    contained = (x.square()+y.square()).hi <= size*size
                elif square:
                    contained = x.lo >= 0 and y.lo >= 0 and x.hi <= size and y.hi <= size
                else:
                    contained = True
                    for a,b in zip(container,container[1:]+container[:1]):
                        cross = (b[0]-a[0])*(y-a[1])-(b[1]-a[1])*(x-a[0])
                        if cross.lo < 0:
                            contained = False
                            break
                checks['containment'] += 1
                if not contained:
                    errors.append(f'object {i}: containment not proved by exact rational intervals')
        checks['dimensions'] += 1
        shapes.append(pieces)
    for i,pieces in enumerate(shapes):
        for j in range(i):
            checks['object_pairs'] += 1
            if any(not _interval_sat_disjoint(a,b) for a in pieces for b in shapes[j]):
                errors.append(f'objects {j},{i}: separation not proved by exact rational intervals')
    return size,'container_radius' if circle else 'container_side'


def verify_witness(witness: dict) -> dict:
    """Return a self-contained exact admissibility certificate or rejection.

    Supported equal circles have radius 1 unless object_radius is supplied.
    Heterogeneous circles require an ordered canonical prescribed_radii array.
    Circle containers are centered at (0,0), square containers are [0,L]^2.
    Polygon shapes have exact fixed unit dimensions defined in SHAPES. Rational
    rotations form a dense subset of all planar rotations but not every rotation.
    """
    errors = []
    checks = {"containment": 0, "dimensions": 0, "object_pairs": 0}
    encoded = json.dumps(witness, sort_keys=True, separators=(",", ":")).encode()
    result = {
        "checker": "packing_engine.verify", "checker_version": VERSION,
        "witness_sha256": hashlib.sha256(encoded).hexdigest(),
        "arithmetic": "exact fractions.Fraction", "valid": False,
        "errors": errors, "checks": checks,
        "proves": "admissibility of the stated witness only; no novelty or optimality claim",
    }
    try:
        n = witness["n"]
        if isinstance(n, bool) or not isinstance(n, int) or n <= 0:
            raise ValueError("n must be a positive integer")
        if len(witness["objects"]) != n:
            raise ValueError("object count differs from n")
        family = witness["family"]
        if family in ("circles_in_circle", "circles_in_square", "heterogeneous_circles_in_circle", "heterogeneous_circles_in_square", "variable_circles_in_square"):
            value, objective = _circle_check(witness, errors, checks)
        elif family in ("squares_in_square", "polygons_in_square", "polygons_in_circle", "polygons_in_polygon"):
            if isinstance(witness.get("shape"), dict) or family == "polygons_in_polygon":
                value, objective = _interval_polygon_check(witness, errors, checks)
                result["arithmetic"] = "exact rational intervals with integer-square-root radical enclosures"
                result["radical_decimal_digits"] = 50
            else:
                value, objective = _polygon_check(witness, errors, checks)
        else:
            raise ValueError(f"unsupported family: {family}")
        result.update(objective=exact_string(value), objective_name=objective,
                      n=n, family=family, valid=not errors)
    except (ValueError, KeyError, TypeError, ZeroDivisionError, OverflowError) as exc:
        errors.append(f"malformed or unsupported witness: {exc}")
    return result


def verify_instance(witness: dict, instance: dict) -> dict:
    """Prove admissibility and bind dimensions/normalization to a catalog instance.

    A well-formed authoritative catalog remains an external prerequisite. This
    does not turn bibliographic assertions or benchmark intervals into theorems.
    """
    result = verify_witness(witness)
    result["instance_id"] = instance.get("id")
    result["instance_sha256"] = hashlib.sha256(json.dumps(instance, sort_keys=True,
                                        separators=(",", ":")).encode()).hexdigest()
    errors = result["errors"]
    before = len(errors)
    try:
        if witness["n"] != instance["n"]:
            raise ValueError("witness n differs from catalog instance")
        family = instance["family"]
        expected_family = family
        mode = instance.get("radii_mode", "equal")
        if family in ("circles_in_circle", "circles_in_square"):
            radii = instance.get("radii")
            if mode == "prescribed":
                expected_family = "heterogeneous_" + family
                if radii is None or len(radii) != instance["n"]:
                    raise ValueError("catalog lacks complete canonical prescribed radii")
            elif mode == "equal":
                radii = ["1"] * instance["n"]
            else:
                raise ValueError("unsupported catalog radii mode")
            if any(rational(o["r"]) != rational(r) for o, r in zip(witness["objects"], radii)):
                raise ValueError("witness radii differ from canonical catalog radii")
        elif family == "variable_circles_in_square":
            if rational(witness["container"]["side"]) != 1:
                raise ValueError("variable circles require unit square")
        elif family in ("squares_in_square", "polygons_in_square", "polygons_in_circle", "polygons_in_polygon"):
            desc = instance.get("shape", {"kind": "regular_polygon", "sides": 4, "side": "1"})
            if desc["kind"] == "regular_polygon":
                if desc.get("sides") not in (3,4,5,6,8) or rational(desc.get("side", "1")) != 1:
                    raise ValueError("canonical regular polygon unsupported or not unit edge")
                shape = "unit_square" if desc["sides"] == 4 else {"kind":"regular_polygon","sides":desc["sides"],"side":"1"}
            else:
                shape = {"dom": "domino", "domino": "domino", "tan": "right_isosceles_triangle", "right_isosceles_triangle": "right_isosceles_triangle", "l": "L_tromino", "L": "L_tromino", "l_tromino": "L_tromino", "L_tromino": "L_tromino"}.get(desc["kind"])
                if shape is None or rational(desc.get("unit", "1")) != 1:
                    raise ValueError("unsupported canonical compound shape or dimensions")
            actual_shape = witness.get("shape", "unit_square")
            if isinstance(actual_shape,dict) and actual_shape.get("kind") == "regular_polygon":
                if actual_shape.get("sides") != desc.get("sides") or rational(actual_shape.get("side","1")) != 1:
                    raise ValueError("witness shape differs from canonical catalog shape")
            elif actual_shape != shape:
                raise ValueError("witness shape differs from canonical catalog shape")
            if family == "polygons_in_polygon":
                if witness["container"]["sides"] != instance["container_shape"]["sides"]:
                    raise ValueError("witness container differs from canonical catalog shape")
        else:
            raise ValueError("unsupported canonical catalog family")
        if witness["family"] != expected_family:
            raise ValueError("witness family differs from canonical catalog family")
        if result.get("objective_name") != instance.get("objective_quantity"):
            raise ValueError("objective quantity differs from canonical catalog instance")
        sense = "maximize" if family == "variable_circles_in_square" else "minimize"
        if instance.get("objective") != sense:
            raise ValueError("objective sense differs from canonical catalog instance")
    except (ValueError, KeyError, TypeError, ZeroDivisionError) as exc:
        errors.append(f"catalog binding failed: {exc}")
    result["canonical_binding_valid"] = len(errors) == before
    result["valid"] = result["valid"] and result["canonical_binding_valid"]
    return result


def compare_bound(value, benchmark_interval: dict, sense="minimize") -> dict:
    """Conservative strict comparison, NOT a provenance/novelty determination.

    benchmark_interval must give justified lower and upper exact endpoints.
    A displayed decimal alone is insufficient to call this function.
    """
    value = rational(value)
    lo = rational(benchmark_interval["lower"])
    hi = rational(benchmark_interval["upper"])
    if lo > hi:
        raise ValueError("reversed benchmark interval")
    if sense not in ("minimize", "maximize"):
        raise ValueError("sense must be minimize or maximize")
    improves = value < lo if sense == "minimize" else value > hi
    return {"strictly_better_than_entire_interval": improves,
            "sense": sense, "candidate": exact_string(value),
            "benchmark_lower": exact_string(lo), "benchmark_upper": exact_string(hi),
            "novelty_verified": False}


def render_svg(witness, path):
    """Illustration only; exact certificate is computed separately."""
    from html import escape
    family = witness["family"]
    square, circle = family.endswith("_square"), family.endswith("_circle")
    size = float(rational(witness["container"]["radius" if circle else "side"]))
    container_poly = None
    if square:
        low, width = 0., size
    elif circle:
        low, width = -size, 2*size
    else:
        vertices = _regular_vertices(witness["container"]["sides"])
        container_poly = [(size*float((x.lo+x.hi)/2),size*float((y.lo+y.hi)/2)) for x,y in vertices]
        reach = max(max(abs(x),abs(y)) for x,y in container_poly)
        low, width = -reach, 2*reach
    margin = width*.025; stroke=width/1200
    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{low-margin} {low-margin} {width+2*margin} {width+2*margin}" width="900" height="900">',
           '<rect x="-100000" y="-100000" width="200000" height="200000" fill="white"/>']
    if square:
        svg.append(f'<rect x="0" y="0" width="{size}" height="{size}" fill="none" stroke="#111" stroke-width="{2*stroke}"/>')
    elif circle:
        svg.append(f'<circle cx="0" cy="0" r="{size}" fill="none" stroke="#111" stroke-width="{2*stroke}"/>')
    else:
        pts=" ".join(f"{x},{y}" for x,y in container_poly)
        svg.append(f'<polygon points="{pts}" fill="none" stroke="#111" stroke-width="{2*stroke}"/>')
    for i,obj in enumerate(witness["objects"]):
        if "circles" in family:
            x,y,r=(float(rational(obj[k])) for k in ("x","y","r"))
            svg.append(f'<circle cx="{x}" cy="{y}" r="{r}" fill="#9ac9e8" fill-opacity=".7" stroke="#195171" stroke-width="{stroke}"><title>{i}</title></circle>')
        else:
            for poly in _interval_shape(witness.get("shape","unit_square"),obj):
                pts=" ".join(f"{float((x.lo+x.hi)/2)},{float((y.lo+y.hi)/2)}" for x,y in poly)
                svg.append(f'<polygon points="{escape(pts)}" fill="#9ac9e8" fill-opacity=".7" stroke="#195171" stroke-width="{stroke}"/>')
    svg.append('</svg>')
    Path(path).write_text("\n".join(svg))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("witness")
    parser.add_argument("--output")
    parser.add_argument("--instance", help="canonical catalog instance JSON to bind to")
    parser.add_argument("--svg")
    args = parser.parse_args()
    witness = json.loads(Path(args.witness).read_text())
    certificate = (verify_instance(witness, json.loads(Path(args.instance).read_text()))
                   if args.instance else verify_witness(witness))
    text = json.dumps(certificate, indent=2) + "\n"
    if args.output:
        Path(args.output).write_text(text)
    else:
        print(text, end="")
    if args.svg and certificate["valid"]:
        render_svg(witness, args.svg)
    raise SystemExit(0 if certificate["valid"] else 1)


if __name__ == "__main__":
    main()
