"""Deterministic CPU-budgeted numerical packing search.

Witnesses produced here remain NUMERICAL candidates until checked independently.
Sequential linear programming uses sparse local contact constraints; L-BFGS
continuation minimizes overlap after topology-changing mutations.
"""
from __future__ import annotations
import json
import math
import os
from pathlib import Path
import time
import warnings

# Set before importing numerical libraries in a fresh worker.
for _name in ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','NUMEXPR_NUM_THREADS'):
    os.environ.setdefault(_name, '1')
import numpy as np
from scipy.optimize import minimize, linprog
from scipy.spatial.distance import pdist
from scipy.sparse import coo_matrix
from .geometry import near_pairs, contact_signature, convex_parts, compound_overlap


class BudgetExpired(Exception):
    pass


def atomic_json(path, data):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + f'.{os.getpid()}.tmp')
    with temporary.open('w') as stream:
        json.dump(data, stream, separators=(',', ':'), allow_nan=False)
        stream.flush(); os.fsync(stream.fileno())
    os.replace(temporary, path)


def _family(instance):
    value = instance.get('family', '')
    return {'circle_in_circle':'circles_in_circle','equal_circles_in_circle':'circles_in_circle',
            'equal_circles_in_square':'circles_in_square','circle_in_square':'circles_in_square'}.get(value,value)


def _as_float(value):
    if isinstance(value,str) and '/' in value:
        from fractions import Fraction
        return float(Fraction(value))
    return float(value)


def _initial(instance, rng):
    n = int(instance['n']); family = _family(instance)
    witness = instance.get('initial_witness') or instance.get('witness')
    path = instance.get('coordinates_path') or instance.get('seed_path')
    if witness is None and path and Path(path).is_file():
        with open(path) as stream: witness = json.load(stream)
    if witness and 'objects' in witness:
        points = np.array([[_as_float(o['x']), _as_float(o['y'])] for o in witness['objects']])
        radii = np.array([_as_float(o.get('r',1)) for o in witness['objects']])
        if family == 'circles_in_square':
            points -= float(witness['container']['side']) / 2
        return points, radii, 'published_coordinates'
    coordinates = instance.get('seed_coordinates')
    radii = np.asarray([_as_float(r) for r in instance.get('radii', [1.] * n)], dtype=float)
    if coordinates is not None:
        return np.asarray(coordinates, dtype=float), radii, 'provided_coordinates'
    m = math.ceil(math.sqrt(n * 1.5))
    lattice = np.array([(2*i + j%2, math.sqrt(3)*j) for i in range(-m,m+1) for j in range(-m,m+1)],dtype=float)
    if family == 'circles_in_circle':
        order = np.argsort(np.linalg.norm(lattice,axis=1), kind='stable')
    else:
        order = np.argsort(np.max(np.abs(lattice),axis=1), kind='stable')
    points = lattice[order[:n]] * max(radii)
    points += rng.normal(0,1e-5,size=points.shape)
    return points, radii, 'hexagonal_lattice'


def _feasible(points, radii, family):
    """Float repair by global dilation; exact verifier must check the output."""
    points = np.array(points, dtype=float, copy=True)
    if family == 'circles_in_square':
        low = (points-radii[:,None]).min(axis=0)
        high = (points+radii[:,None]).max(axis=0)
        points -= (low+high)/2
    pairs = near_pairs(points, 2*max(radii)*(1+1e-9))
    if len(pairs):
        distances = np.linalg.norm(points[pairs[:,0]]-points[pairs[:,1]],axis=1)
        if min(distances) < 1e-14: return None
        scale = max(1.,float(np.max((radii[pairs[:,0]]+radii[pairs[:,1]])/distances)))
        points *= scale * (1+3e-14)
    if family == 'circles_in_circle':
        size = float(np.max(np.linalg.norm(points,axis=1)+radii))
    else:
        size = float(np.max(np.abs(points)+radii[:,None]))
    size = size*(1+3e-14)+1e-13
    return points, size


def _witness(points, radii, size, family, exact_radii=None):
    def number(value): return format(float(value), '.17g')
    shifted = points if family == 'circles_in_circle' else points + size
    exact_radii = exact_radii or [number(r) for r in radii]
    return {'family':family if len(set(exact_radii)) == 1 else family.replace('circles_', 'heterogeneous_circles_', 1),'n':len(points),
            **({'object_radius':exact_radii[0]} if len(set(exact_radii)) == 1 else {'prescribed_radii':exact_radii}),
            'container':{'radius':number(size)} if family == 'circles_in_circle' else {'side':number(2*size)},
            'objects':[{'x':number(p[0]),'y':number(p[1]),'r':r} for p,r in zip(shifted,exact_radii)]}


def _energy(points_flat, radii, size, family, deadline):
    if time.process_time() >= deadline: raise BudgetExpired
    points = points_flat.reshape(-1,2)
    pairs = near_pairs(points,2*max(radii))
    gradient = np.zeros_like(points); energy = 0.
    if len(pairs):
        delta = points[pairs[:,0]]-points[pairs[:,1]]
        dist = np.sqrt((delta*delta).sum(axis=1)+1e-26)
        gap = np.maximum(radii[pairs[:,0]]+radii[pairs[:,1]]-dist,0)
        energy += float(gap@gap)
        force = (-2*gap/dist)[:,None]*delta
        for k in (0,1):
            gradient[:,k] += np.bincount(pairs[:,0],weights=force[:,k],minlength=len(points))
            gradient[:,k] -= np.bincount(pairs[:,1],weights=force[:,k],minlength=len(points))
    if family == 'circles_in_circle':
        norm = np.sqrt((points*points).sum(axis=1)+1e-26)
        gap = np.maximum(norm+radii-size,0)
        energy += float(gap@gap)
        gradient += (2*gap/norm)[:,None]*points
    else:
        gap = np.maximum(np.abs(points)+radii[:,None]-size,0)
        energy += float((gap*gap).sum()); gradient += 2*gap*np.sign(points)
    return energy,gradient.ravel()


def _soft_polish(points, radii, size, family, deadline, iterations=120):
    result = minimize(_energy,points.ravel(),args=(radii,size,family,deadline),jac=True,
                      method='L-BFGS-B',options={'maxiter':iterations,'ftol':1e-15,'gtol':1e-9,'maxls':25})
    return result.x.reshape(-1,2)


def _linear_polish(points, radii, size, family, deadline, trust=.05):
    """Sparse sequential LP. Pair tangents are sufficient separation constraints."""
    n = len(points); rows=[]; cols=[]; data=[]; rhs=[]
    def row(coefficients,b):
        idx=len(rhs); rhs.append(float(b))
        for col,value in coefficients:
            rows.append(idx); cols.append(col); data.append(float(value))
    pairs=near_pairs(points,2*max(radii)+4*trust)
    for i,j in pairs:
        delta=points[i]-points[j]; distance=np.linalg.norm(delta)
        if distance<1e-12: continue
        direction=delta/distance
        row([(2*i,-direction[0]),(2*i+1,-direction[1]),
             (2*j,direction[0]),(2*j+1,direction[1])],distance-radii[i]-radii[j])
    for i,p in enumerate(points):
        if family=='circles_in_circle':
            norm=np.linalg.norm(p)
            if norm<1e-12: continue
            row([(2*i,p[0]/norm),(2*i+1,p[1]/norm),(2*n,-1)],size-radii[i]-norm)
        else:
            for k in (0,1):
                for sign in (-1,1): row([(2*i+k,sign),(2*n,-1)],size-radii[i]-sign*p[k])
    matrix=coo_matrix((data,(rows,cols)),shape=(len(rhs),2*n+1)).tocsr()
    objective=np.zeros(2*n+1); objective[-1]=1
    remaining=deadline-time.process_time()
    if remaining<=.02: raise BudgetExpired
    with warnings.catch_warnings():
        warnings.filterwarnings('ignore',message='Unrecognized options detected')
        result=linprog(objective,A_ub=matrix,b_ub=rhs,bounds=[(-trust,trust)]*(2*n+1),
                       method='highs',options={'time_limit':min(remaining,3.),'threads':1,
                       'primal_feasibility_tolerance':1e-9,'dual_feasibility_tolerance':1e-9})
    if result.x is None: return points,size
    return points+result.x[:-1].reshape(-1,2),size+result.x[-1]


def _mutate(points,radii,size,family,rng,operator,temperature):
    proposal=points.copy(); n=len(points)
    if operator=='contact_mutation':
        anchor=int(rng.integers(n)); d=np.linalg.norm(points-points[anchor],axis=1)
        selected=np.argsort(d)[:min(n,int(rng.integers(3,9)))]; center=points[selected].mean(axis=0)
        angle=rng.normal(0,.06+temperature); c,s=math.cos(angle),math.sin(angle)
        proposal[selected]=(points[selected]-center)@np.array([[c,s],[-s,c]])+center
    elif operator=='boundary_rearrangement':
        norms=np.linalg.norm(points,axis=1) if family=='circles_in_circle' else np.max(np.abs(points),axis=1)
        selected=np.flatnonzero(norms>size-3*max(radii))
        if len(selected):
            i=int(rng.choice(selected)); proposal[i]+=rng.normal(0,.15+temperature,size=2)
    elif operator=='remove_reinsert':
        i=int(rng.integers(n)); samples=rng.uniform(-size,size,size=(64,2))
        if family=='circles_in_circle': samples=samples[np.linalg.norm(samples,axis=1)<size-radii[i]]
        if len(samples):
            other=np.delete(points,i,axis=0); rr=np.delete(radii,i)
            scores=(np.linalg.norm(samples[:,None,:]-other[None,:,:],axis=2)-rr[None,:]).min(axis=1)
            proposal[i]=samples[int(np.argmax(scores))]
    elif operator=='anneal':
        selected=rng.choice(n,size=max(1,n//10),replace=False)
        proposal[selected]+=rng.normal(0,temperature+.01,size=(len(selected),2))
    elif operator=='compression':
        proposal*=1-1e-4
    else: proposal+=rng.normal(0,.002+temperature*.05,size=proposal.shape)
    return proposal


def _run_circle_search(instance,seed,cpu_seconds,checkpoint_path,progress_callback=None):
    family=_family(instance)
    if family not in ('circles_in_circle','circles_in_square'):
        raise NotImplementedError(f'No record search adapter for {family}; geometry kernels are available')
    started=time.process_time(); deadline=started+float(cpu_seconds); rng=np.random.default_rng(seed)
    points,radii,initialization=_initial(instance,rng)
    exact_radii = instance.get('radii')
    seed_witness=instance.get('initial_witness') or instance.get('witness')
    seed_path=instance.get('coordinates_path') or instance.get('seed_path')
    if seed_witness is None and seed_path and Path(seed_path).is_file(): seed_witness=json.loads(Path(seed_path).read_text())
    if exact_radii is None and seed_witness: exact_radii=[o.get('r','1') for o in seed_witness['objects']]
    if exact_radii is None: exact_radii=['1']*int(instance['n'])
    exact_radii=[str(r) for r in exact_radii]
    if len(points)!=int(instance['n']): raise ValueError('Seed object count differs from instance')
    repaired=_feasible(points,radii,family)
    if repaired is None: raise ValueError('Seed contains coincident centers')
    best,best_size=repaired; iteration=0; history=[]; operators={}; prior_cpu=0.
    checkpoint=Path(checkpoint_path)
    if checkpoint.is_file():
        state=json.loads(checkpoint.read_text())
        if state.get('instance_id')==instance['id']:
            best=np.asarray(state['best_points']); best_size=float(state['best_size'])
            iteration=state.get('iteration',0); history=state.get('history',[])
            operators=state.get('operators',{}); prior_cpu=state.get('total_search_cpu_seconds',0.)
            if state.get('seed')==seed and 'rng_state' in state: rng.bit_generator.state=state['rng_state']
            initialization='checkpoint'
    previous_operators=json.loads(json.dumps(state.get('total_operators',operators) if checkpoint.is_file() and state.get('instance_id')==instance['id'] else operators)); operators={}; history=[]
    round_start_objective=best_size if family=='circles_in_circle' else 2*best_size
    def save():
        objective=best_size if family=='circles_in_circle' else 2*best_size
        result={'status':'numerical_candidate','instance_id':instance['id'],'seed':seed,'objective':objective,
                'witness':_witness(best,radii,best_size,family,exact_radii),'history':history[-500:],
                'operators':operators,'total_operators':_merge_operator_stats(previous_operators,operators),
                'round_start_objective':round_start_objective,'objective_gain':round_start_objective-objective,
                'contact_signature':contact_signature(best,radii,best_size,family),
                'iteration':iteration,'best_points':best.tolist(),'best_size':best_size,
                'rng_state':rng.bit_generator.state,'initialization':initialization,
                'cpu_seconds':time.process_time()-started,'total_search_cpu_seconds':prior_cpu+time.process_time()-started}
        atomic_json(checkpoint,result)
        if progress_callback: progress_callback(result)
        return result
    save(); last_save=time.process_time(); temperature=.04
    anneal_points=best.copy(); anneal_energy=float("inf")
    choices=instance.get('search_operators') or ['linear_polish','compression','linear_polish','contact_mutation','boundary_rearrangement','perturb_polish','anneal','remove_reinsert']
    try:
        while time.process_time()<deadline-.01:
            operator=choices[iteration%len(choices)]; before=best_size; attempt_start=time.process_time()
            if operator=='linear_polish':
                proposal,raw_size=_linear_polish(best,radii,best_size,family,deadline,trust=.05/(1+iteration*.002))
            else:
                proposal=_mutate(anneal_points if operator=='anneal' else best,radii,best_size,family,rng,operator,temperature)
                proposal=_soft_polish(proposal,radii,best_size*(1-2e-5),family,deadline)
                if operator=='anneal':
                    energy,_=_energy(proposal.ravel(),radii,best_size*(1-2e-5),family,deadline)
                    if energy<anneal_energy or rng.random()<math.exp(min(0.,(anneal_energy-energy)/max(1e-10,temperature**3))):
                        anneal_points=proposal.copy();anneal_energy=energy
            candidate=_feasible(proposal,radii,family)
            if candidate is not None:
                p,size=candidate
                if size<best_size:
                    best,best_size=p,size
                    history.append({'iteration':iteration,'operator':operator,'objective':size if family=='circles_in_circle' else 2*size,
                                    'cpu_seconds':prior_cpu+time.process_time()-started})
            stats=operators.setdefault(operator,{'attempts':0,'improvements':0,'cpu_seconds':0.,'size_gain':0.})
            stats['attempts']+=1; stats['cpu_seconds']+=time.process_time()-attempt_start
            if best_size<before: stats['improvements']+=1; stats['size_gain']+=before-best_size
            iteration+=1; temperature=max(.005,temperature*.999)
            if best_size<before or time.process_time()-last_save>2:
                save(); last_save=time.process_time()
    except BudgetExpired: pass
    return save()


def polygon_soft_energy(poses,kind,container_side,continuation=1.):
    """Reusable compound SAT soft-overlap objective over x,y,angle poses.

    This kernel supports regular convex polygons and predefined nonconvex pieces.
    It is not used for unsupported benchmark instances or for certification.
    """
    pieces=[convex_parts(kind,p[:2],p[2],continuation) for p in np.asarray(poses).reshape(-1,3)]
    energy=0.
    for i,a in enumerate(pieces):
        vertices=np.concatenate(a); outside=np.maximum(np.abs(vertices)-container_side/2,0)
        energy+=float((outside*outside).sum())
        for b in pieces[:i]: energy+=max(0.,compound_overlap(a,b))**2
    return energy


def _polygon_kind(instance):
    shape=instance.get('shape', {})
    kind=shape.get('kind','unit_square' if instance['family']=='squares_in_square' else 'regular_polygon')
    if kind=='regular_polygon':
        sides=int(shape.get('sides',4)); return 'unit_square' if sides==4 else sides
    return {'square':'unit_square','dom':'domino','tan':'right_isosceles_triangle','L':'l_tromino','l':'l_tromino','L_tromino':'l_tromino','right_triangle':'right_isosceles_triangle'}.get(kind,kind)


def _polygon_container(instance):
    family=instance['family']
    if family.endswith('_circle'): return 'circle',None
    if family.endswith('_square'): return 'square',4
    container=instance.get('container_shape',instance.get('container',{}))
    return 'polygon',int(container.get('sides',3))


def _polygon_parts(poses,kind):
    return [convex_parts(kind,p[:2],p[2]) for p in poses]


def _separating_row(a,b,ci,cj):
    """Choose best SAT branch for a fixed-orientation pair of convex parts."""
    delta=cj-ci; best=None
    for polygon in (a,b):
        edges=np.roll(polygon,-1,axis=0)-polygon
        for edge in edges:
            axis=np.array([-edge[1],edge[0]]); norm=np.linalg.norm(axis)
            if norm<1e-15: continue
            axis/=norm
            if np.dot(delta,axis)<0: axis=-axis
            displacement=float(np.dot(delta,axis))
            extent=float(np.max((a-ci)@axis)-np.min((b-cj)@axis))
            clearance=displacement-extent
            if best is None or clearance>best[0]: best=(clearance,axis,extent,displacement)
    return best


def _polygon_extent(parts,poses):
    return max(float(np.linalg.norm(p-poses[i,:2],axis=1).max()) for i,obj in enumerate(parts) for p in obj)


def _polygon_repair(poses,kind,container_kind,container_sides):
    poses=np.array(poses,copy=True); parts=_polygon_parts(poses,kind)
    reach=2*_polygon_extent(parts,poses); pairs=near_pairs(poses[:,:2],reach)
    factor=1.
    for i,j in pairs:
        for a in parts[i]:
            for b in parts[j]:
                # Minimum scaling across all separating axes, not just maximum current gap.
                ratios=[]; delta=poses[j,:2]-poses[i,:2]
                for polygon in (a,b):
                    edges=np.roll(polygon,-1,axis=0)-polygon
                    axes=np.column_stack((-edges[:,1],edges[:,0]))
                    norms=np.linalg.norm(axes,axis=1); axes=axes[norms>1e-12]/norms[norms>1e-12,None]
                    displacements=axes@delta
                    axes[displacements<0]*=-1; displacements=np.abs(displacements)
                    extents=np.max((a-poses[i,:2])@axes.T,axis=0)-np.min((b-poses[j,:2])@axes.T,axis=0)
                    ratios.extend((extents[displacements>1e-12]/displacements[displacements>1e-12]).tolist())
                if not ratios: return None
                factor=max(factor,min(ratios))
    poses[:,:2]*=factor*(1+3e-10)
    vertices=np.concatenate([p for obj in _polygon_parts(poses,kind) for p in obj])
    if container_kind=='square':
        lower=vertices.min(axis=0); upper=vertices.max(axis=0)
        poses[:,:2]-=(lower+upper)/2
        size=float(np.max(upper-lower))*(1+3e-10)+1e-9
    elif container_kind=='circle': size=float(np.linalg.norm(vertices,axis=1).max())*(1+3e-10)+1e-9
    else:
        normals=np.column_stack((np.cos((np.arange(container_sides)+.5)*2*np.pi/container_sides),
                                  np.sin((np.arange(container_sides)+.5)*2*np.pi/container_sides)))
        size=float((vertices@normals.T).max())*2*math.tan(math.pi/container_sides)*(1+3e-10)+1e-9
    return poses,size


def _polygon_lp(poses,kind,size,container_kind,container_sides,deadline,trust=.03):
    n=len(poses); parts=_polygon_parts(poses,kind); rows=[];cols=[];values=[];rhs=[]
    def row(coefficients,b):
        index=len(rhs);rhs.append(float(b))
        for j,value in coefficients: rows.append(index);cols.append(j);values.append(float(value))
    pairs=near_pairs(poses[:,:2],2*_polygon_extent(parts,poses)+4*trust)
    for i,j in pairs:
        for a in parts[i]:
            for b in parts[j]:
                clearance,axis,extent,displacement=_separating_row(a,b,poses[i,:2],poses[j,:2])
                row([(2*i,axis[0]),(2*i+1,axis[1]),(2*j,-axis[0]),(2*j+1,-axis[1])],clearance)
    for i,obj in enumerate(parts):
        for vertex in np.concatenate(obj):
            if container_kind=='square':
                for k in (0,1):
                    for sign in (-1,1): row([(2*i+k,sign),(2*n,-.5)],size/2-sign*vertex[k])
            elif container_kind=='circle':
                norm=np.linalg.norm(vertex)
                if norm>1e-15: row([(2*i,vertex[0]/norm),(2*i+1,vertex[1]/norm),(2*n,-1)],size-norm)
            else:
                for j in range(container_sides):
                    theta=(j+.5)*2*np.pi/container_sides; axis=np.array([math.cos(theta),math.sin(theta)])
                    apothem_factor=1/(2*math.tan(math.pi/container_sides))
                    row([(2*i,axis[0]),(2*i+1,axis[1]),(2*n,-apothem_factor)],size*apothem_factor-np.dot(vertex,axis))
    remaining=deadline-time.process_time()
    if remaining<.01: raise BudgetExpired
    matrix=coo_matrix((values,(rows,cols)),shape=(len(rhs),2*n+1)).tocsr();objective=np.zeros(2*n+1);objective[-1]=1
    with warnings.catch_warnings():
        warnings.filterwarnings('ignore',message='Unrecognized options detected')
        result=linprog(objective,A_ub=matrix,b_ub=rhs,bounds=[(-trust,trust)]*(2*n+1),method='highs',
                       options={'time_limit':min(remaining,3.),'threads':1,'primal_feasibility_tolerance':1e-9})
    proposal=poses.copy()
    if result.x is not None: proposal[:,:2]+=result.x[:-1].reshape(-1,2)
    return proposal


def _polygon_witness(poses,kind,size,container_kind,container_sides,instance):
    from fractions import Fraction
    number=lambda value: format(float(value),'.17g')
    canonical=kind in ('unit_square','domino','l_tromino','right_isosceles_triangle')
    objects=[]
    for x,y,angle in poses:
        obj={'x':number(x+(size/2 if container_kind=='square' else 0)),
             'y':number(y+(size/2 if container_kind=='square' else 0))}
        if True:
            t=Fraction(float(math.tan(angle/2))).limit_denominator(10**10)
            c=(1-t*t)/(1+t*t);s=2*t/(1+t*t)
            if kind=='unit_square':
                obj['x']=str(Fraction(obj['x'])-(c-s)/2);obj['y']=str(Fraction(obj['y'])-(s+c)/2)
            obj['rotation']={'cos':str(c),'sin':str(s)}
        objects.append(obj)
    container={'radius':number(size)} if container_kind=='circle' else {'side':number(size)}
    if container_kind=='polygon': container['sides']=container_sides
    witness={'family':instance['family'],'n':len(poses),'container':container,'objects':objects}
    if canonical: witness['shape']='L_tromino' if kind=='l_tromino' else kind
    else: witness['shape']={'kind':'regular_polygon','sides':int(kind),'side':'1'}
    return witness


def _run_polygon_search(instance,seed,cpu_seconds,checkpoint_path,progress_callback=None):
    started=time.process_time();deadline=started+cpu_seconds;rng=np.random.default_rng(seed)
    n=int(instance['n']);kind=_polygon_kind(instance);container_kind,container_sides=_polygon_container(instance)
    witness=instance.get('initial_witness');path=instance.get('coordinates_path')
    if path and Path(path).is_file(): witness=json.loads(Path(path).read_text())
    if witness:
        poses=np.array([[float(o['x']),float(o['y']),math.radians(float(o.get('angle_degrees',0)))] for o in witness['objects']])
        if container_kind=='square': poses[:,:2]-=float(witness['container']['side'])/2
        initialization='published_coordinates'
    else:
        width=math.ceil(math.sqrt(n));spacing=2.2 if kind!='unit_square' else 1.01
        poses=np.array([[(i%width-(width-1)/2)*spacing,(i//width-(width-1)/2)*spacing,0.] for i in range(n)])
        initialization='grid'
    best,best_size=_polygon_repair(poses,kind,container_kind,container_sides)
    checkpoint=Path(checkpoint_path);iteration=0;history=[];operators={};prior_cpu=0.
    if checkpoint.is_file():
        state=json.loads(checkpoint.read_text())
        if state.get('instance_id')==instance['id'] and 'best_poses' in state:
            best=np.asarray(state['best_poses']);best_size=state['best_size'];iteration=state['iteration']
            history=state.get('history',[]);operators=state.get('operators',{});prior_cpu=state.get('total_search_cpu_seconds',0)
            if state.get('seed')==seed:rng.bit_generator.state=state['rng_state']
            initialization='checkpoint'
    previous_operators=json.loads(json.dumps(state.get('total_operators',operators) if checkpoint.is_file() and state.get('instance_id')==instance['id'] else operators)); operators={}; history=[]
    round_start_objective=best_size
    def save():
        result={'status':'numerical_candidate','instance_id':instance['id'],'seed':seed,'objective':best_size,
                'witness':_polygon_witness(best,kind,best_size,container_kind,container_sides,instance),
                'best_poses':best.tolist(),'best_size':best_size,'history':history[-500:],
                'operators':operators,'total_operators':_merge_operator_stats(previous_operators,operators),
                'round_start_objective':round_start_objective,'objective_gain':round_start_objective-best_size,
                'iteration':iteration,'rng_state':rng.bit_generator.state,
                'initialization':initialization,'cpu_seconds':time.process_time()-started,
                'total_search_cpu_seconds':prior_cpu+time.process_time()-started,
                'contact_signature':{'angle_histogram':np.histogram(np.mod(best[:,2],np.pi/2),bins=12,range=(0,np.pi/2))[0].tolist()}}
        atomic_json(checkpoint,result)
        if progress_callback: progress_callback(result)
        return result
    save();last_save=time.process_time()
    choices=['fixed_angle_lp','angle_mutation','tilted_band','cluster_rearrangement','young_corner']
    try:
        while time.process_time()<deadline-.01:
            operator=choices[iteration%len(choices)];before=best_size;attempt=time.process_time();proposal=best.copy()
            if operator=='angle_mutation':
                i=int(rng.integers(n));proposal[i,2]+=rng.normal(0,.01)
            elif operator=='tilted_band':
                k=int(rng.integers(2));anchor=float(rng.choice(best[:,k]));selected=np.abs(best[:,k]-anchor)<.7
                proposal[selected,2]+=rng.normal(0,.005)
            elif operator=='cluster_rearrangement':
                i=int(rng.integers(n));selected=np.argsort(np.linalg.norm(best[:,:2]-best[i,:2],axis=1))[:min(n,4)]
                proposal[selected,:2]+=rng.normal(0,.005,size=(len(selected),2));proposal[selected,2]+=rng.normal(0,.003)
            elif operator=='young_corner':
                k=int(rng.integers(2));sign=int(rng.choice([-1,1]));scores=sign*best[:,k]+np.abs(best[:,1-k])
                selected=np.argsort(scores)[-min(n,5):];proposal[selected,2]+=rng.choice([-1,1])*math.pi/180
            proposal=_polygon_lp(proposal,kind,best_size,container_kind,container_sides,deadline)
            candidate=_polygon_repair(proposal,kind,container_kind,container_sides)
            if candidate is not None and candidate[1]<best_size:
                best,best_size=candidate;history.append({'iteration':iteration,'operator':operator,'objective':best_size,
                                                        'cpu_seconds':prior_cpu+time.process_time()-started})
            stats=operators.setdefault(operator,{'attempts':0,'improvements':0,'cpu_seconds':0.,'size_gain':0.})
            stats['attempts']+=1;stats['cpu_seconds']+=time.process_time()-attempt
            if best_size<before:stats['improvements']+=1;stats['size_gain']+=before-best_size
            iteration+=1
            if best_size<before or time.process_time()-last_save>2:save();last_save=time.process_time()
    except BudgetExpired:pass
    return save()


def supported(instance):
    return _family(instance) in ('variable_circles_in_square','circles_in_circle','circles_in_square','squares_in_square',
        'polygons_in_circle','polygons_in_square','polygons_in_polygon','nonconvex_in_square',
        'nonconvex_in_circle','nonconvex_in_polygon')


def run_search(instance,seed,cpu_seconds,checkpoint_path,progress_callback=None):
    if _family(instance)=='variable_circles_in_square':
        return _run_variable_search(instance,seed,cpu_seconds,checkpoint_path,progress_callback)
    if _family(instance) in ('circles_in_circle','circles_in_square'):
        return _run_circle_search(instance,seed,cpu_seconds,checkpoint_path,progress_callback)
    if supported(instance):
        return _run_polygon_search(instance,seed,cpu_seconds,checkpoint_path,progress_callback)
    raise NotImplementedError(f"Unsupported search family: {instance.get('family')}")


def structural_square_family(k):
    """Explicit infinite grid family n=k^2, L=k: known construction, no novelty."""
    k=int(k)
    if k<1: raise ValueError('k must be positive')
    return {'family':'squares_in_square','shape':'unit_square','n':k*k,'container':{'side':str(k)},
            'objects':[{'x':str(i),'y':str(j),'rotation':{'cos':'1','sin':'0'}} for i in range(k) for j in range(k)],
            'construction':'known square grid; not a new bound'}


def _variable_lp(points,radii,deadline,trust=.015):
    n=len(points);rows=[];cols=[];values=[];rhs=[]
    def row(coefficients,b):
        index=len(rhs);rhs.append(float(b))
        for j,value in coefficients:rows.append(index);cols.append(j);values.append(float(value))
    for i,j in near_pairs(points,2*max(radii)+8*trust):
        delta=points[j]-points[i];distance=np.linalg.norm(delta)
        if distance<1e-12:continue
        direction=delta/distance
        row([(3*i,direction[0]),(3*i+1,direction[1]),(3*i+2,1),
             (3*j,-direction[0]),(3*j+1,-direction[1]),(3*j+2,1)],distance-radii[i]-radii[j])
    for i,p in enumerate(points):
        for k in (0,1):
            row([(3*i+k,-1),(3*i+2,1)],p[k]-radii[i])
            row([(3*i+k,1),(3*i+2,1)],1-p[k]-radii[i])
    remaining=deadline-time.process_time()
    if remaining<.01:raise BudgetExpired
    matrix=coo_matrix((values,(rows,cols)),shape=(len(rhs),3*n)).tocsr();objective=np.zeros(3*n);objective[2::3]=-1
    bounds=[bound for r in radii for bound in [(-trust,trust),(-trust,trust),(max(-trust,1e-10-r),trust)]]
    with warnings.catch_warnings():
        warnings.filterwarnings('ignore',message='Unrecognized options detected')
        result=linprog(objective,A_ub=matrix,b_ub=rhs,bounds=bounds,method='highs',
                       options={'time_limit':min(remaining,3.),'threads':1,'primal_feasibility_tolerance':1e-9})
    if result.x is None:return points,radii
    delta=result.x.reshape(-1,3)
    return points+delta[:,:2],radii+delta[:,2]


def _variable_repair(points,radii):
    points=np.array(points,copy=True);radii=np.array(radii,copy=True)
    radii=np.minimum(radii,np.minimum(points,1-points).min(axis=1))
    factor=1.
    for i,j in near_pairs(points,2*max(radii)):
        factor=min(factor,float(np.linalg.norm(points[i]-points[j])/(radii[i]+radii[j])))
    radii*=max(0.,factor)*(1-5e-13)
    if min(radii)<=0:return None
    return points,radii


def _run_variable_search(instance,seed,cpu_seconds,checkpoint_path,progress_callback=None):
    started=time.process_time();deadline=started+cpu_seconds;rng=np.random.default_rng(seed);n=int(instance['n'])
    path=instance.get('coordinates_path');witness=instance.get('initial_witness')
    if path and Path(path).is_file():witness=json.loads(Path(path).read_text())
    if witness:
        points=np.array([[float(o['x']),float(o['y'])] for o in witness['objects']]);radii=np.array([float(o['r']) for o in witness['objects']])
    else:
        m=math.ceil(math.sqrt(n));points=np.array([[(i%m+.5)/m,(i//m+.5)/m] for i in range(n)]);radii=np.full(n,.49/m)
    best,best_radii=_variable_repair(points,radii);iteration=0;history=[];operators={};prior_cpu=0.;checkpoint=Path(checkpoint_path)
    if checkpoint.is_file():
        state=json.loads(checkpoint.read_text())
        if state.get('instance_id')==instance['id'] and 'best_radii' in state:
            best=np.asarray(state['best_points']);best_radii=np.asarray(state['best_radii']);iteration=state['iteration']
            history=state.get('history',[]);operators=state.get('operators',{});prior_cpu=state.get('total_search_cpu_seconds',0.)
            if state.get('seed')==seed:rng.bit_generator.state=state['rng_state']
    previous_operators=json.loads(json.dumps(state.get('total_operators',operators) if checkpoint.is_file() and state.get('instance_id')==instance['id'] else operators)); operators={}; history=[]
    round_start_objective=float(best_radii.sum())
    def save():
        number=lambda v:format(float(v),'.17g')
        witness={'family':'variable_circles_in_square','n':n,'container':{'side':'1'},
                 'objects':[{'x':number(p[0]),'y':number(p[1]),'r':number(r)} for p,r in zip(best,best_radii)]}
        result={'status':'numerical_candidate','instance_id':instance['id'],'seed':seed,'objective':float(best_radii.sum()),
                'witness':witness,'best_points':best.tolist(),'best_radii':best_radii.tolist(),'iteration':iteration,
                'history':history[-500:],'operators':operators,'total_operators':_merge_operator_stats(previous_operators,operators),
                'round_start_objective':round_start_objective,'objective_gain':float(best_radii.sum())-round_start_objective,
                'rng_state':rng.bit_generator.state,
                'cpu_seconds':time.process_time()-started,'total_search_cpu_seconds':prior_cpu+time.process_time()-started,
                'contact_signature':contact_signature(best-.5,best_radii,.5,'circles_in_square')}
        atomic_json(checkpoint,result)
        if progress_callback:progress_callback(result)
        return result
    save();last_save=time.process_time()
    try:
        while time.process_time()<deadline-.01:
            operator='radius_contact_lp' if iteration%4!=3 else 'radius_cluster_mutation';before=float(best_radii.sum());attempt=time.process_time()
            points=best.copy();radii=best_radii.copy()
            if operator=='radius_cluster_mutation':
                selected=rng.choice(n,size=max(1,n//20),replace=False)
                points[selected]+=rng.normal(0,.002,size=(len(selected),2));radii[selected]*=.95
            points,radii=_variable_lp(points,radii,deadline)
            candidate=_variable_repair(points,radii)
            if candidate is not None and candidate[1].sum()>best_radii.sum():
                best,best_radii=candidate;history.append({'iteration':iteration,'operator':operator,'objective':float(best_radii.sum()),
                                                         'cpu_seconds':prior_cpu+time.process_time()-started})
            stats=operators.setdefault(operator,{'attempts':0,'improvements':0,'cpu_seconds':0.,'objective_gain':0.})
            stats['attempts']+=1;stats['cpu_seconds']+=time.process_time()-attempt
            if best_radii.sum()>before:stats['improvements']+=1;stats['objective_gain']+=float(best_radii.sum())-before
            iteration+=1
            if best_radii.sum()>before or time.process_time()-last_save>2:save();last_save=time.process_time()
    except BudgetExpired:pass
    return save()


def _merge_operator_stats(prior,current):
    merged=json.loads(json.dumps(prior))
    for operator,stats in current.items():
        out=merged.setdefault(operator,{})
        for key,value in stats.items():out[key]=out.get(key,0)+value
    return merged
