"""Unit L-tromino search in a dilated L; numerical candidates, never proofs.

Isolated engine: fixed-angle SAT LP, angle and topology mutations, optional
integer-cell MILP initializer, and exact four-reptile fallback. All optimization
uses the caller's process-CPU deadline; scheduler hard limits remain authoritative.
"""
from __future__ import annotations
import os
for _name in ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','NUMEXPR_NUM_THREADS'):
    os.environ.setdefault(_name,'1')
import json,math,time,warnings
from pathlib import Path
from fractions import Fraction
import numpy as np
from scipy.optimize import linprog,milp,Bounds,LinearConstraint
from scipy.sparse import coo_matrix
from .geometry import convex_parts
from .search import BudgetExpired,atomic_json,_polygon_parts,_separating_row,_merge_operator_stats

VERSION='l-container-search-v1'


def rotate(v,theta):
    c,s=math.cos(theta),math.sin(theta)
    return np.asarray(v)@np.array([[c,s],[-s,c]])


def reptile_initial(n):
    """Subdivide the exact four-copy L dissection, then deterministically delete."""
    if n<1:raise ValueError('Positive object count required')
    poses=np.array([[0.,0.,0.] ]);side=1
    children=[(0,0,0),(4,0,math.pi/2),(0,4,-math.pi/2),(1,1,0)]
    while len(poses)<n:
        poses=np.array([[*(rotate(p[:2],a)+side*np.array([x,y])),p[2]+a]
                        for x,y,a in children for p in poses])
        side*=2
    # Retain a compact portion; no claim these are published configurations.
    center=poses[:,:2]+np.array([rotate([.8,.8],p[2]) for p in poses])
    order=np.lexsort((np.arange(len(poses)),np.max(center,axis=1)))
    return poses[order[:n]],float(side)


def containment_size(parts):
    """Minimal short side after positive placement, including x=y edge crossings."""
    vertices=np.concatenate([p for obj in parts for p in obj])
    result=float(vertices.max()/2)
    for obj in parts:
        for part in obj:
            result=max(result,float(np.minimum(part[:,0],part[:,1]).max()))
            for p,q in zip(part,np.roll(part,-1,axis=0)):
                dp=p[0]-p[1];dq=q[0]-q[1]
                if dp*dq<0:
                    cross=p+(q-p)*(dp/(dp-dq))
                    result=max(result,float(cross[0]))
    return result


def repair(poses):
    # Distinct rotated L objects may share the same anchor. Scale interior
    # reference points instead; anchor-distance repair incorrectly rejects them.
    poses=np.array(poses,copy=True,dtype=float)
    offsets=np.array([rotate([.8,.8],p[2]) for p in poses])
    centers=poses[:,:2]+offsets;parts=_polygon_parts(poses,'l_tromino');factor=1.
    for i in range(len(poses)):
        for j in range(i):
            delta=centers[j]-centers[i]
            if np.linalg.norm(delta)>4.5:continue
            for a in parts[i]:
                for b in parts[j]:
                    normal=np.concatenate([axes(a),axes(b)])
                    displacement=normal@delta
                    normal[displacement<0]*=-1;displacement=np.abs(displacement)
                    extent=((a-centers[i])@normal.T).max(axis=0)-((b-centers[j])@normal.T).min(axis=0)
                    valid=displacement>1e-12
                    if not np.any(valid):return None
                    factor=max(factor,float(np.min(extent[valid]/displacement[valid])))
    poses[:,:2]=centers*(factor*(1+3e-10))-offsets
    parts=_polygon_parts(poses,'l_tromino')
    lower=np.concatenate([p for obj in parts for p in obj]).min(axis=0)
    poses[:,:2]+=(1e-8-lower)
    size=containment_size(_polygon_parts(poses,'l_tromino'))+1e-8
    return poses,size


def axes(part):
    edge=np.roll(part,-1,axis=0)-part
    normal=np.column_stack([-edge[:,1],edge[:,0]])
    normal/=np.linalg.norm(normal,axis=1)[:,None]
    return np.concatenate([normal,-normal,[[1,0],[-1,0],[0,1],[0,-1]]])


def fixed_angle_lp(poses,size,deadline,trust=.15):
    n=len(poses);parts=_polygon_parts(poses,'l_tromino');rows=[];cols=[];values=[];rhs=[]
    def row(coef,b):
        k=len(rhs);rhs.append(b)
        for j,v in coef:rows.append(k);cols.append(j);values.append(v)
    for i in range(n):
        if time.process_time()>=deadline:raise BudgetExpired
        for j in range(i):
            for a in parts[i]:
                for b in parts[j]:
                    gap,axis,_,_=_separating_row(a,b,poses[i,:2],poses[j,:2])
                    row([(2*i,axis[0]),(2*i+1,axis[1]),(2*j,-axis[0]),(2*j+1,-axis[1])],gap-1e-9)
        for p in parts[i]:
            for k in (0,1):
                row([(2*i+k,-1)],float(p[:,k].min())-1e-9)
                row([(2*i+k,1),(2*n,-2)],2*size-float(p[:,k].max())-1e-9)
            aa=axes(p);corners=np.array([[1,1],[2,1],[2,2],[1,2]])
            notch_min=(corners@aa.T).min(axis=0);support=(p@aa.T).max(axis=0)
            index=int(np.argmax(size*notch_min-support));axis=aa[index]
            row([(2*i,axis[0]),(2*i+1,axis[1]),(2*n,-notch_min[index])],size*notch_min[index]-support[index]-1e-9)
    remaining=deadline-time.process_time()
    if remaining<=.005:raise BudgetExpired
    matrix=coo_matrix((values,(rows,cols)),shape=(len(rhs),2*n+1)).tocsr()
    objective=np.zeros(2*n+1);objective[-1]=1
    with warnings.catch_warnings():
        warnings.filterwarnings('ignore',message='Unrecognized options detected')
        result=linprog(objective,A_ub=matrix,b_ub=rhs,bounds=[(-trust,trust)]*(2*n)+[(-min(trust,size/2),trust)],
                       method='highs',options={'threads':1,'time_limit':min(remaining,2.),'primal_feasibility_tolerance':1e-9})
    out=poses.copy()
    if result.x is not None:out[:,:2]+=result.x[:-1].reshape(-1,2)
    return out,{'status':int(result.status),'has_solution':result.x is not None}


def integer_initial(n,deadline):
    """Find n disjoint unit-cell trominoes in integer-sided L using a binary MILP."""
    side=math.ceil(math.sqrt(n));cells=[(x,y) for x in range(2*side) for y in range(2*side) if x<side or y<side]
    lookup={p:i for i,p in enumerate(cells)};placements=[];seen=set()
    base=np.array([[0,0],[1,0],[0,1]])
    for turn in range(4):
        a=turn*math.pi/2
        corners=np.rint(rotate(np.array([[0,0],[1,0],[1,1],[0,1]]),a)).astype(int)
        rotated=np.rint(rotate(base,a)).astype(int)+corners.min(axis=0)
        for x in range(2*side+1):
            for y in range(2*side+1):
                occupied=tuple(sorted((int(u+x),int(v+y)) for u,v in rotated))
                if occupied in seen or not all(p in lookup for p in occupied):continue
                seen.add(occupied);placements.append((x,y,a,occupied))
    if time.process_time()>=deadline:raise BudgetExpired
    rr=[];cc=[]
    for j,p in enumerate(placements):
        rr.extend([lookup[c] for c in p[3]]+[len(cells)]);cc.extend([j]*4)
    matrix=coo_matrix((np.ones(len(rr)),(rr,cc)),shape=(len(cells)+1,len(placements))).tocsc()
    lower=np.r_[np.zeros(len(cells)),n];upper=np.r_[np.ones(len(cells)),n]
    # A tiny deterministic compactness preference; exact cell constraints define feasibility.
    objective=np.array([(p[0]+p[1])/(100*max(1,len(placements))) for p in placements])
    remaining=deadline-time.process_time()
    if remaining<=.01:raise BudgetExpired
    with warnings.catch_warnings():
        warnings.filterwarnings('ignore',message='Unrecognized options detected')
        result=milp(objective,integrality=np.ones(len(placements)),bounds=Bounds(0,1),
                    constraints=LinearConstraint(matrix,lower,upper),options={'threads':1,'time_limit':min(remaining,2.),'mip_rel_gap':.1})
    if result.x is None:return None,{'status':int(result.status),'placements':len(placements)}
    selected=[placements[i] for i,v in enumerate(result.x) if v>.5]
    used=[cell for p in selected for cell in p[3]]
    if len(selected)!=n or len(set(used))!=3*n:return None,{'status':'invalid_integer_incumbent'}
    return np.array([p[:3] for p in selected]),{'status':int(result.status),'placements':len(placements),'side':side}


def witness(poses,size):
    objects=[]
    for x,y,a in poses:
        t=Fraction(float(math.tan(a/2))).limit_denominator(10**10)
        c=(1-t*t)/(1+t*t);s=2*t/(1+t*t)
        # Exact cardinal rotations avoid representing pi by a very large tangent.
        turn=round(a/(math.pi/2))
        if abs(a-turn*math.pi/2)<1e-14:c,s=[(1,0),(0,1),(-1,0),(0,-1)][turn%4]
        objects.append({'x':format(float(x),'.17g'),'y':format(float(y),'.17g'),'rotation':{'cos':str(c),'sin':str(s)}})
    return {'family':'polygons_in_nonconvex','shape':'L_tromino','n':len(poses),
            'container':{'kind':'L_tromino','side':format(float(size),'.17g')},'objects':objects}


def run_l_container(instance,seed,cpu_seconds,checkpoint_path,progress_callback=None):
    started=time.process_time();deadline=started+cpu_seconds;path=Path(checkpoint_path);rng=np.random.default_rng(seed)
    if instance['family']!='polygons_in_nonconvex' or instance.get('shape',{}).get('kind') not in ('l_tromino','L_tromino') or instance.get('container_shape',{}).get('kind')!='l_tromino':
        raise ValueError('This adapter supports only unit L-trominoes in an L container')
    n=int(instance['n']);state=None;iteration=0;prior_cpu=0.;previous={};initialization='four_reptile_deletion'
    if n<1 or Fraction(str(instance.get('shape',{}).get('unit',instance.get('shape',{}).get('side','1'))))!=1:raise ValueError('Positive count and unit L required')
    poses,_=reptile_initial(n);best,size=repair(poses)
    if path.is_file():
        candidate=json.loads(path.read_text())
        if candidate.get('instance_id')==instance['id'] and len(candidate.get('best_poses',[]))==n:
            state=candidate
            if state.get('method')==VERSION:best,size=np.array(state['best_poses']),float(state['best_size'])
            else:best,size=repair(np.array(state['best_poses']))
            iteration=state.get('iteration',0)
            prior_cpu=state.get('total_search_cpu_seconds',0.);previous=state.get('total_operators',state.get('operators',{}));initialization='checkpoint'
            if state.get('seed')==seed and 'rng_state' in state:rng.bit_generator.state=state['rng_state']
    start_size=size;operators={};history=[];diagnostics=[]
    initializers_completed=set((state or {}).get('initializers_completed',[]));source_provenance=(state or {}).get('source_provenance')
    def save():
        result={'instance_id':instance['id'],'seed':seed,'method':VERSION,'status':'numerical_candidate',
                'objective':size,'best_size':size,'best_poses':best.tolist(),'witness':witness(best,size),
                'round_start_objective':start_size,'objective_gain':start_size-size,'iteration':iteration,
                'operators':operators,'total_operators':_merge_operator_stats(previous,operators),
                'cpu_seconds':time.process_time()-started,'total_search_cpu_seconds':prior_cpu+time.process_time()-started,
                'history':history[-500:],'diagnostics':diagnostics[-100:],'rng_state':rng.bit_generator.state,'initialization':initialization,
                'initializers_completed':sorted(initializers_completed),'source_provenance':source_provenance,
                'contact_signature':{'angle_histogram':np.histogram(np.mod(best[:,2],2*np.pi),bins=16,range=(0,2*np.pi))[0].tolist()}}
        atomic_json(path,result)
        if progress_callback:progress_callback(result)
        return result
    save();last_save=time.process_time()
    choices=['fixed_angle_lp','angle_mutation','cluster_quarter_turn','notch_cluster','reinsert']
    try:
        while time.process_time()<deadline-.02:
            if instance.get('l_diagram_target') and 'diagram_initializer' not in initializers_completed:op='diagram_initializer'
            elif 'integer_cell_initializer' not in initializers_completed:op='integer_cell_initializer'
            else:op=choices[iteration%len(choices)]
            before=size;t=time.process_time();proposal=best.copy();detail={}
            if op=='diagram_initializer':
                initializers_completed.add(op)
                from .l_diagram_seed_v1 import extract
                try:
                    source_provenance=extract(instance,instance['l_diagram_target'],deadline)
                    proposal=np.asarray(source_provenance['best_poses']);detail={'status':'source_diagram_fit','origin':source_provenance['origin']}
                except (ValueError,OSError,ImportError) as exc:
                    proposal=None;detail={'status':'source_diagram_rejected','reason':str(exc)}
                    source_provenance={'target':instance['l_diagram_target'],'status':'rejected','reason':str(exc)}
            elif op=='integer_cell_initializer':
                initializers_completed.add(op)
                proposal,detail=integer_initial(n,min(deadline,time.process_time()+min(2.,cpu_seconds*.2)))
            else:
                i=int(rng.integers(n))
                if op=='angle_mutation':proposal[i,2]+=rng.normal(0,.03)
                elif op in ('cluster_quarter_turn','notch_cluster'):
                    scores=np.linalg.norm(best[:,:2]-(best[i,:2] if op=='cluster_quarter_turn' else np.array([size,size])),axis=1)
                    selected=np.argsort(scores)[:min(3,n)];center=best[selected,:2].mean(axis=0)
                    a=float(rng.choice([-1,1]))*(math.pi/2 if op=='cluster_quarter_turn' else .04)
                    proposal[selected,:2]=rotate(proposal[selected,:2]-center,a)+center;proposal[selected,2]+=a
                elif op=='reinsert':
                    # A whole-object orientation/arm change, not merely a small angle perturbation.
                    proposal[i,:2]=rng.uniform(0,max(.1,2*size-2),2)
                    if np.all(proposal[i,:2]>size):proposal[i,int(rng.integers(2))]*=.4
                    proposal[i,2]=float(rng.integers(4))*math.pi/2
                proposal,detail=fixed_angle_lp(proposal,size,deadline,trust=.15 if op=='fixed_angle_lp' else .4)
            candidate=repair(proposal) if proposal is not None and time.process_time()<deadline else None
            if op=='diagram_initializer' and source_provenance is not None:
                source_provenance['repaired_objective']=None if candidate is None else candidate[1]
                source_provenance['adopted_as_numerical_start']=candidate is not None and candidate[1]<size
            if candidate is not None and candidate[1]<size:
                best,size=candidate;history.append({'operator':op,'iteration':iteration,'objective':size,'cpu_seconds':time.process_time()-started})
            stats=operators.setdefault(op,{'attempts':0,'improvements':0,'cpu_seconds':0.,'size_gain':0.})
            stats['attempts']+=1;stats['cpu_seconds']+=time.process_time()-t;stats['improvements']+=int(size<before);stats['size_gain']+=before-size
            diagnostics.append({'operator':op,'iteration':iteration,**detail});iteration+=1
            if size<before or time.process_time()-last_save>2:save();last_save=time.process_time()
    except BudgetExpired:diagnostics.append({'status':'process_cpu_deadline'})
    return save()
