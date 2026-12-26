"""Versioned numerical contact graphs. NOT feasibility or graph-isomorphism proofs.

Witness input only; no dependency on mutable search/checkpoint state. Circle
gaps are Euclidean; convex polygon gaps are signed separating-axis gaps.
Compound polygons use all declared convex parts. Boundary nodes form a cycle
for polygonal containers, or one node for a circular wall. All boundary sides
have the same label, so rotations/reflections of the container are not pinned.
Six-round 1-WL hashes are invariant under relabeling but can collide on
nonisomorphic graphs. Connected-component sizes supplement that invariant.
"""
from __future__ import annotations
import argparse
from collections import Counter, defaultdict
from fractions import Fraction
import hashlib
import json
import math
from pathlib import Path
import time

import numpy as np
from scipy.spatial import cKDTree

VERSION = 'contact-topology-v1'


def number(x):
    return float(Fraction(str(x)))


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def graph_signature(labels, edges, rounds=6):
    """Permutation-invariant, incomplete 1-WL invariant; not isomorphism proof."""
    adjacency = [set() for _ in labels]
    for i, j in edges:
        if i == j or not (0 <= i < len(labels) and 0 <= j < len(labels)):
            raise ValueError('invalid graph edge')
        adjacency[i].add(j); adjacency[j].add(i)
    colors = [digest(label) for label in labels]
    traces = [sorted(Counter(colors).items())]
    for _ in range(rounds):
        colors = [digest([colors[i], sorted(colors[j] for j in neighbors)])
                  for i, neighbors in enumerate(adjacency)]
        traces.append(sorted(Counter(colors).items()))
    seen = set(); components = []
    for i in range(len(labels)):
        if i in seen:
            continue
        stack = [i]; seen.add(i); count = 0
        while stack:
            j = stack.pop(); count += 1
            for k in adjacency[j] - seen:
                seen.add(k); stack.append(k)
        components.append(count)
    structure = {'wl_traces': traces, 'component_sizes': sorted(components),
                 'degree_histogram': sorted(Counter(map(len, adjacency)).items()),
                 'vertices': len(labels), 'edges': sum(map(len, adjacency)) // 2}
    return {'wl_hash': digest(structure), 'wl_rounds': rounds,
            **{k: v for k, v in structure.items() if k != 'wl_traces'}}


def _local_parts(shape):
    if isinstance(shape, dict):
        if shape['kind'] != 'regular_polygon':
            raise ValueError('unsupported polygon shape dictionary')
        n = int(shape['sides']); scale = number(shape.get('side', '1'))
        a = np.arange(n) * (2 * math.pi / n)
        return [scale * np.column_stack((np.cos(a), np.sin(a))) / (2 * math.sin(math.pi / n))]
    shapes = {'unit_square': [[(0,0),(1,0),(1,1),(0,1)]],
              'domino': [[(0,0),(2,0),(2,1),(0,1)]],
              'right_isosceles_triangle': [[(0,0),(1,0),(0,1)]],
              'L_tromino': [[(0,0),(2,0),(2,1),(0,1)], [(0,1),(1,1),(1,2),(0,2)]],
              'l_tromino': [[(0,0),(2,0),(2,1),(0,1)], [(0,1),(1,1),(1,2),(0,2)]]}
    return [np.array(p, dtype=float) for p in shapes[shape]]


def _sat_gap(a, b):
    edges = np.concatenate((np.roll(a, -1, axis=0)-a, np.roll(b, -1, axis=0)-b))
    axes = np.column_stack((-edges[:,1], edges[:,0]))
    axes /= np.linalg.norm(axes, axis=1)[:,None]
    pa, pb = a @ axes.T, b @ axes.T
    return float(np.maximum(pb.min(axis=0)-pa.max(axis=0), pa.min(axis=0)-pb.max(axis=0)).max())


def contact_graph(witness, tolerance=1e-4):
    """Absolute canonical-unit tolerance. abs(gap)<=tol defines an edge.

    Overlaps/containment violations deeper than tol are counted separately,
    never silently turned into contact edges. Numbers remain floating-point.
    """
    if not math.isfinite(tolerance) or tolerance <= 0:
        raise ValueError('positive finite diagnostic tolerance required')
    objects = witness['objects']; n = witness['n']
    if n != len(objects) or not n:
        raise ValueError('object count')
    family = witness['family']; container = witness['container']
    circles = all('r' in x for x in objects)
    circle_wall = 'radius' in container
    if not circle_wall and (family.endswith('_nonconvex') or container.get('kind') == 'l_tromino'):
        raise ValueError('nonconvex container not supported by this diagnostic')
    sides = 1 if circle_wall else int(container.get('sides', 4))
    labels = []; edges = []; gaps = []; overlap_count = 0; violation_count = 0
    positions = np.array([[number(o['x']), number(o['y'])] for o in objects])
    if not np.isfinite(positions).all():
        raise ValueError('nonfinite coordinates')
    if circles:
        radii = np.array([number(o['r']) for o in objects])
        if np.any(radii <= 0):
            raise ValueError('nonpositive radius')
        labels = ['circle:r='+format(r, '.12g') for r in radii]
        centers = positions; reaches = radii
        parts = None
    else:
        local = _local_parts(witness['shape']); parts = []
        for o, p in zip(objects, positions):
            if 'rotation' in o:
                c, s = (number(o['rotation'][k]) for k in ('cos','sin'))
            else:
                a = math.radians(number(o.get('angle_degrees', 0))); c, s = math.cos(a), math.sin(a)
            parts.append([v @ np.array([[c,s],[-s,c]]) + p for v in local])
        all_vertices = [np.concatenate(x) for x in parts]
        centers = np.array([v.mean(axis=0) for v in all_vertices])
        reaches = np.array([np.linalg.norm(v-c,axis=1).max() for v,c in zip(all_vertices,centers)])
        labels = ['polygon:'+json.dumps(witness['shape'],sort_keys=True)]*n
    pairs = cKDTree(centers).query_pairs(2*max(reaches)+tolerance, output_type='ndarray')
    for i, j in pairs:
        if np.linalg.norm(centers[i]-centers[j]) > reaches[i]+reaches[j]+tolerance:
            continue
        gap = (float(np.linalg.norm(centers[i]-centers[j])-radii[i]-radii[j]) if circles
               else min(_sat_gap(a,b) for a in parts[i] for b in parts[j]))
        if gap < -tolerance:
            overlap_count += 1
        elif gap <= tolerance:
            edges.append([int(i),int(j)]); gaps.append(gap)
    object_edge_count = len(edges)
    labels += ['boundary:circle' if circle_wall else 'boundary:side'] * sides
    if sides > 1:
        edges.extend([[n+i,n+(i+1)%sides] for i in range(sides)])
    for i in range(n):
        if circle_wall:
            wall_gaps = [number(container['radius'])-(np.linalg.norm(centers[i])+radii[i] if circles
                         else max(np.linalg.norm(v,axis=1).max() for v in parts[i]))]
        elif sides == 4 and (family.endswith('_square') or family == 'variable_circles_in_square'):
            side = number(container['side'])
            if circles:
                x,y = centers[i];r = radii[i];wall_gaps = [x-r,y-r,side-x-r,side-y-r]
            else:
                v = all_vertices[i];lo=v.min(axis=0);hi=v.max(axis=0)
                wall_gaps = [lo[0],lo[1],side-hi[0],side-hi[1]]
        else:
            a=(np.arange(sides)+.5)*2*math.pi/sides
            normals=np.column_stack((np.cos(a),np.sin(a)))
            apothem=number(container['side'])/(2*math.tan(math.pi/sides))
            wall_gaps=(apothem-centers[i]@normals.T-radii[i] if circles else
                       apothem-(all_vertices[i]@normals.T).max(axis=0))
        for j,gap in enumerate(wall_gaps):
            if gap < -tolerance:
                violation_count += 1
            elif gap <= tolerance:
                edges.append([i,n+j]);gaps.append(float(gap))
    signature = graph_signature(labels, edges)
    object_signature = graph_signature(labels[:n], edges[:object_edge_count])
    return {'version':VERSION,'diagnostic_only':True,'feasibility_certified':False,
            'tolerance_absolute':tolerance,'units':'canonical witness length units',
            'radius_label_precision':'12 significant decimal digits; diagnostic colors only',
            'polygon_gap':'maximum signed normalized SAT-axis gap per convex pair; minimum over compound pairs',
            'object_count':n,'labels':labels,'edges':edges,'object_edge_count':object_edge_count,
            'boundary_contact_count':len(gaps)-object_edge_count,'max_contact_abs_gap':max(map(abs,gaps),default=0),
            'deep_overlap_pairs':overlap_count,'deep_boundary_violations':violation_count,
            'signature':signature,'object_only_signature':object_signature}


def audit_archive(source, output, round_number=1, tolerances=(1e-6,1e-4), cpu_limit=25):
    started=time.process_time();output=Path(output);output.mkdir(parents=True,exist_ok=True)
    raw=Path(source).read_bytes();rows=[];clusters=defaultdict(list);errors=[];seen=set()
    rounds = {round_number} if isinstance(round_number, int) else set(round_number)
    for line in raw.splitlines():
        attempt=json.loads(line)
        if attempt.get('round') not in rounds or attempt.get('kind')!='search' or attempt.get('status')!='completed':
            continue
        result=attempt.get('result') or {};witness=result.get('witness')
        if witness is None:
            errors.append({'job_id':attempt.get('job_id'),'error':'completed attempt lacks archived witness'});continue
        ident=attempt['instance_id']; job=attempt.get('job_id',attempt.get('id'))
        if job in seen:continue
        seen.add(job)
        if time.process_time()-started>cpu_limit:
            errors.append({'job_id':job,'error':'diagnostic CPU cap reached'});break
        try:
            graphs=[contact_graph(witness,t)for t in tolerances]
            record={'instance_id':ident,'job_id':job,'round':attempt['round'],'group':attempt['instance']['group'],
                    'witness_sha256':digest(witness),'objective':result.get('objective'),'graphs':graphs}
            path=output/(job+'.json');path.write_text(json.dumps(record,separators=(',',':'))+'\n')
            rows.append({'instance_id':ident,'job_id':job,'round':attempt['round'],'group':record['group'],'path':str(path),
                         'witness_sha256':record['witness_sha256'],
                         'signatures':[g['signature']['wl_hash']for g in graphs],
                         'object_edges':[g['object_edge_count']for g in graphs],
                         'boundary_contacts':[g['boundary_contact_count']for g in graphs],
                         'violations':[[g['deep_overlap_pairs'],g['deep_boundary_violations']]for g in graphs]})
            for t,g in zip(tolerances,graphs):
                clusters[(t,g['signature']['wl_hash'])].append({'instance_id':ident,'job_id':job})
        except (ValueError,KeyError,TypeError) as error:
            errors.append({'job_id':job,'instance_id':ident,'error':str(error)})
    by_instance=defaultdict(list)
    for row in rows:
        by_instance[row['instance_id']].append(row)
    repeated=[{'instance_id':ident,'attempts':len(items),'rounds':sorted({x['round']for x in items}),
               'distinct_wl_buckets_per_tolerance':[len({x['signatures'][i]for x in items})for i in range(len(tolerances))],
               'members':[{'job_id':x['job_id'],'round':x['round'],'signatures':x['signatures']}for x in items]}
              for ident,items in sorted(by_instance.items())if len(items)>1]
    report={'version':VERSION,'source_path':str(source),'source_snapshot_sha256':hashlib.sha256(raw).hexdigest(),
            'source_snapshot_bytes':len(raw),'rounds':sorted(rounds),'tolerances':list(tolerances),
            'interpretation':'WL-equivalent diagnostic buckets, not proven graph isomorphism or geometric equivalence; no feasibility proof.',
            'archive_scope':'Completed archived result witnesses only; no live checkpoints or inputs modified. One final witness per attempt; intermediate accepted moves were not archived.',
            'records':rows,'clusters':[{'tolerance':t,'wl_hash':h,'members':m}for(t,h),m in sorted(clusters.items())],
            'same_instance_comparisons':repeated,'errors':errors,'cpu_seconds':time.process_time()-started}
    (output/'summary.json').write_text(json.dumps(report,indent=2)+'\n')
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--archive',default='results/all_attempts.jsonl')
    parser.add_argument('--output',default='results/topology_v1/round_1');parser.add_argument('--cpu-limit',type=float,default=25)
    parser.add_argument('--rounds',type=int,nargs='+',default=[1],help='Completed search rounds to compare, e.g. --rounds 1 2')
    args=parser.parse_args();r=audit_archive(args.archive,args.output,round_number=args.rounds,cpu_limit=args.cpu_limit)
    print(json.dumps({'records':len(r['records']),'clusters':len(r['clusters']),'errors':r['errors'],'cpu_seconds':r['cpu_seconds']}))


if __name__=='__main__':main()
