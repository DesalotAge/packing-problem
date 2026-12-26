"""Numerical geometric primitives; none of these functions is a proof checker."""
from __future__ import annotations
import math
import numpy as np
from scipy.spatial import cKDTree


def near_pairs(points, distance):
    """Spatial neighbor grid/tree query; all unordered pairs within distance."""
    return cKDTree(points).query_pairs(float(distance), output_type='ndarray')


def contact_signature(points, radii, container, family, tolerance=1e-4):
    """Permutation-invariant degree/contact histogram for cheap diversity scoring."""
    p = near_pairs(points, 2 * max(radii) + tolerance)
    degrees = np.zeros(len(points), dtype=int)
    if len(p):
        d = np.linalg.norm(points[p[:, 0]] - points[p[:, 1]], axis=1)
        p = p[d <= radii[p[:, 0]] + radii[p[:, 1]] + tolerance]
        np.add.at(degrees, p[:, 0], 1); np.add.at(degrees, p[:, 1], 1)
    if family == 'circles_in_circle':
        boundary = np.linalg.norm(points, axis=1) + radii >= container - tolerance
    else:
        boundary = np.max(np.abs(points), axis=1) + radii >= container - tolerance
    return {'degree_histogram': np.bincount(degrees).tolist(), 'edges': len(p),
            'boundary_count': int(np.count_nonzero(boundary))}


def polygon_vertices(kind, center=(0., 0.), angle=0., scale=1.):
    """Unit-edge regular polygons, or a standard compound polygon outline."""
    if kind == 'unit_square':
        vertices = np.array([[-.5,-.5],[.5,-.5],[.5,.5],[-.5,.5]])
    elif kind in ('domino', 'l_tromino', 'right_isosceles_triangle'):
        vertices = {'domino': [(0,0),(2,0),(2,1),(0,1)],
                    'l_tromino': [(0,0),(2,0),(2,1),(1,1),(1,2),(0,2)],
                    'right_isosceles_triangle': [(0,0),(1,0),(0,1)]}[kind]
        vertices = np.array(vertices, dtype=float)
    else:
        sides = int(kind)
        theta = np.arange(sides) * (2 * math.pi / sides)
        radius = 1 / (2 * math.sin(math.pi / sides))
        vertices = radius * np.column_stack((np.cos(theta), np.sin(theta)))
    c, s = math.cos(angle), math.sin(angle)
    return scale * (vertices @ np.array([[c,s],[-s,c]])) + np.asarray(center)


def convex_parts(kind, center=(0.,0.), angle=0., scale=1.):
    """Explicit convex decomposition of supported nonconvex unit-cell shapes."""
    if kind != 'l_tromino':
        return [polygon_vertices(kind, center, angle, scale)]
    c, s = math.cos(angle), math.sin(angle)
    transform = np.array([[c,s],[-s,c]]) * scale
    return [np.asarray(v) @ transform + np.asarray(center) for v in
            [[(0,0),(2,0),(2,1),(0,1)], [(0,1),(1,1),(1,2),(0,2)]]]


def sat_overlap(a, b):
    """Signed translation overlap for convex polygons (numerical SAT)."""
    minimum = math.inf
    for polygon in (np.asarray(a), np.asarray(b)):
        edges = np.roll(polygon, -1, axis=0) - polygon
        axes = np.column_stack((-edges[:,1], edges[:,0]))
        lengths = np.linalg.norm(axes, axis=1)
        axes = axes[lengths > 0] / lengths[lengths > 0, None]
        pa, pb = np.asarray(a) @ axes.T, np.asarray(b) @ axes.T
        depths = np.minimum(pa.max(axis=0)-pb.min(axis=0), pb.max(axis=0)-pa.min(axis=0))
        minimum = min(minimum, float(depths.min()))
    return minimum


def compound_overlap(parts_a, parts_b):
    return max(sat_overlap(a,b) for a in parts_a for b in parts_b)
