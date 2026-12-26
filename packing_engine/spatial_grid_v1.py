"""Uniform-grid numerical broad phase. This module is not a certificate checker."""
from __future__ import annotations
import math
import numpy as np


def uniform_grid_pairs(points, cutoff, *, return_stats=False):
    """Return sorted unordered pairs satisfying hypot(dx,dy) <= cutoff.

    Cells have width cutoff. A conservative two-cell halo handles rounding at
    cell/distance boundaries; the final cutoff has no tolerance. Integer-ratio
    floors avoid overflow or lost cell integers for extreme finite coordinates.
    The API is numerical, not an exact-real-arithmetic distance predicate.
    """
    points = np.asarray(points, dtype=float)
    cutoff = float(cutoff)
    if points.ndim != 2 or points.shape[1] != 2 or not np.isfinite(points).all():
        raise ValueError('points must be finite with shape (n,2)')
    if not math.isfinite(cutoff) or cutoff < 0:
        raise ValueError('cutoff must be finite and nonnegative')
    cells = {}
    if cutoff:
        rn, rd = cutoff.as_integer_ratio()
        def cell(v):
            vn, vd = float(v).as_integer_ratio()
            return (vn * rd) // (vd * rn)
        for i, (x, y) in enumerate(points):
            cells.setdefault((cell(x), cell(y)), []).append(i)
    else:
        for i, point in enumerate(points):
            cells.setdefault(tuple(point), []).append(i)
    candidates = []
    for key, indices in cells.items():
        candidates.extend((i, j) for pos, i in enumerate(indices) for j in indices[pos+1:])
        if cutoff:
            for dx in range(3):
                for dy in range(-2, 3):
                    if dx == 0 and dy <= 0:
                        continue
                    other = cells.get((key[0]+dx, key[1]+dy), ())
                    candidates.extend((min(i,j), max(i,j)) for i in indices for j in other)
    pairs = np.asarray(candidates, dtype=np.int64).reshape(-1,2)
    count = len(pairs)
    if count:
        with np.errstate(over='ignore', invalid='ignore'):
            delta = points[pairs[:,0]] - points[pairs[:,1]]
            pairs = pairs[np.hypot(delta[:,0], delta[:,1]) <= cutoff]
        pairs = pairs[np.lexsort((pairs[:,1], pairs[:,0]))]
    stats = {'cells': len(cells), 'candidate_pairs': count, 'accepted_pairs': len(pairs), 'halo': 2}
    return (pairs, stats) if return_stats else pairs
