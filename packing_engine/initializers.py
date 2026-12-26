"""Deterministic compact patches of exact unit-edge tilings (numerical seeds)."""
from __future__ import annotations
import math,time,json
from pathlib import Path
import numpy as np
from scipy.optimize import minimize
from .geometry import convex_parts
from .search import _polygon_repair,_polygon_witness,atomic_json


def triangular_tessellation(extent):
    """Two triangles per lattice cell, canonical vertex east, angles 0 and pi."""
    h=math.sqrt(3)/2;poses=[]
    for a in range(-extent,extent+1):
        for b in range(-extent,extent+1):
            base=np.array([h*b,-a-.5*b])
            poses.append([*(base+[h/3,-.5]),0.])
            poses.append([*(base+[2*h/3,-1.]),math.pi])
    return np.asarray(poses)


def hexagonal_tessellation(extent):
    return np.array([[1.5*a,math.sqrt(3)*(b+a/2),0.] for a in range(-extent,extent+1) for b in range(-extent,extent+1)])


def _size(vertices,container_kind,sides):
    if container_kind=='circle':return np.linalg.norm(vertices,axis=-1).max(axis=-1)
    if container_kind=='square':return 2*np.abs(vertices).max(axis=(-2,-1))
    theta=(np.arange(sides)+.5)*2*np.pi/sides;normals=np.column_stack((np.cos(theta),np.sin(theta)))
    return (vertices@normals.T).max(axis=(-2,-1))*2*math.tan(math.pi/sides)


def compact_tiling_patch(n,shape_sides=3,container_kind='circle',container_sides=None,seed=0,offset_grid=5):
    """Choose complete tiles around translated container centers, then recenter.

    Seed only changes deterministic tie-breaking order; objects remain full tiles.
    Returned poses are numerical and must be independently verified after repair.
    """
    rng=np.random.default_rng(seed);extent=math.ceil(math.sqrt(n))+2
    candidates=triangular_tessellation(extent) if shape_sides==3 else hexagonal_tessellation(extent)
    if shape_sides not in (3,6):raise ValueError('Only triangular and hexagonal tessellations supported')
    order=rng.permutation(len(candidates));candidates=candidates[order]
    vertices=np.array([convex_parts(shape_sides,p[:2],p[2])[0] for p in candidates])
    best=None;seen=set()
    offsets=[np.array([a/offset_grid,b/offset_grid]) for a in range(offset_grid) for b in range(offset_grid)]
    for offset in offsets:
        center=offset.copy()
        for repeat in range(2):
            scores=_size(vertices-center,container_kind,container_sides)
            selected=np.argsort(scores,kind='stable')[:n];key=tuple(sorted(map(int,selected)))
            if key in seen:break
            seen.add(key);flat=vertices[selected].reshape(-1,2)
            # Convex center optimization; no object rotation or collision work here.
            result=minimize(lambda c:float(_size((flat-c)[None,:,:],container_kind,container_sides)[0]),center,
                            method='Nelder-Mead',options={'maxiter':100,'xatol':1e-10,'fatol':1e-10})
            center=result.x;poses=candidates[selected].copy();poses[:,:2]-=center
            repaired=_polygon_repair(poses,shape_sides,container_kind,container_sides)
            if best is None or repaired[1]<best[1]:best=repaired
    return {'best_poses':best[0].tolist(),'best_size':best[1],'initializer':'compact_triangular_tiling' if shape_sides==3 else 'compact_hexagonal_tiling',
            'seed':seed,'candidate_subsets':len(seen),'shape_sides':shape_sides}


def triangle_report():
    from .verify import verify_instance
    started=time.process_time();catalog={i['id']:i for i in map(json.loads,Path('catalog/instances.jsonl').read_text().splitlines())}
    rows=[]
    for n in (7,12):
        instance=catalog[f'tri-in-cir-{n}'];state=compact_tiling_patch(n,seed=23,offset_grid=5)
        state['instance_id']=instance['id'];state['witness']=_polygon_witness(np.asarray(state['best_poses']),3,state['best_size'],'circle',None,instance)
        certificate=verify_instance(state['witness'],instance)
        atomic_json(f'results/pilots/tri-in-cir-{n}-tiling.json',state)
        atomic_json(f'results/pilots/tri-in-cir-{n}-tiling.certificate.json',certificate)
        rows.append({'n':n,'objective':state['best_size'],'verified':certificate['valid'],'errors':certificate['errors'],
                     'candidate_subsets':state['candidate_subsets'],'current_joint_angle_best':1.2656647649141126 if n==7 else 1.5588377464971528,
                     'benchmark_interval':instance['benchmark']['interval']})
    report={'method':'compact alternating triangular tessellation patches; no nonlinear object-angle optimization',
            'runs':rows,'measured_process_cpu_seconds':time.process_time()-started}
    atomic_json('reports/tiling_initializer_pilot.json',report);print(json.dumps(report,indent=2))

if __name__=='__main__':triangle_report()
