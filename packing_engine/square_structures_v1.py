"""Explicit square rearrangements; proposals are numerical, never certificates.

Corner partitions rebuild rows, coherent bands move centers AND orientations,
cluster insertion uses SAT gaps, and adjacent-count transfer changes membership.
These operators deliberately live outside the frozen screening implementation.
"""
from __future__ import annotations
import json, math, time
from pathlib import Path
import numpy as np
from . import search

VERSION = 'square-structures-v1'


def partitions(n, maximum=None):
    """Integer partitions, interpreted as nonincreasing Young-diagram row lengths."""
    if n == 0:
        yield ()
        return
    for first in range(min(n, maximum or n), 0, -1):
        for tail in partitions(n-first, first):
            yield (first,)+tail


def corner_rebuild(poses, side, rng, count=8):
    p=np.asarray(poses,dtype=float).copy();count=min(count,len(p))
    signs=rng.choice([-1.,1.],size=2)
    selected=np.argsort(p[:,:2]@signs)[-count:]
    # Enumerate actual combinatorial row lengths, not merely angle changes.
    choices=[part for part in partitions(count) if len(part)<=math.ceil(math.sqrt(count))+1 and part[0]<=math.ceil(math.sqrt(count))+2]
    part=choices[int(rng.integers(len(choices)))]
    cells=np.array([(col+.5,row+.5) for row,width in enumerate(part) for col in range(width)])
    p[selected,:2]=signs*(side/2-cells);p[selected,2]=0.
    return p,{'partition':list(part),'selected':selected.tolist(),'corner':signs.tolist()}


def coherent_band(poses,rng,angle=None):
    p=np.asarray(poses,dtype=float).copy();anchor=int(rng.integers(len(p)))
    theta=p[anchor,2];u=np.array([math.cos(theta),math.sin(theta)]);v=np.array([-u[1],u[0]])
    alignment=np.abs(np.sin(2*(p[:,2]-theta)))<.08
    selected=np.flatnonzero((np.abs((p[:,:2]-p[anchor,:2])@v)<.55)&alignment)
    if len(selected)<2:selected=np.argsort(np.linalg.norm(p[:,:2]-p[anchor,:2],axis=1))[:min(3,len(p))]
    center=p[selected,:2].mean(axis=0);delta=float(rng.choice([-1.,1.])*.025 if angle is None else angle)
    rotation=np.array([[math.cos(delta),math.sin(delta)],[-math.sin(delta),math.cos(delta)]])
    p[selected,:2]=(p[selected,:2]-center)@rotation+center;p[selected,2]+=delta
    return p,{'selected':selected.tolist(),'angle_change':delta,'pivot':center.tolist()}


def square_gaps(candidate, others):
    """Largest SAT separation for each pair of unit squares (negative=overlap)."""
    others=np.asarray(others,dtype=float).reshape(-1,3)
    if not len(others):return np.empty(0)
    angles=np.column_stack((np.full(len(others),candidate[2]),np.full(len(others),candidate[2]+math.pi/2),others[:,2],others[:,2]+math.pi/2))
    axes=np.stack((np.cos(angles),np.sin(angles)),axis=-1)
    displacement=np.abs(np.einsum('nkd,nd->nk',axes,others[:,:2]-candidate[:2]))
    a=angles-candidate[2];b=angles-others[:,2,None]
    extents=.5*(np.abs(np.cos(a))+np.abs(np.sin(a))+np.abs(np.cos(b))+np.abs(np.sin(b)))
    return np.max(displacement-extents,axis=1)


def insert_one(poses,side,rng,deadline=float('inf')):
    p=np.asarray(poses,dtype=float).reshape(-1,3)
    # Candidate vacancies come from a coarse lattice, pair gaps, and uniform gaps.
    width=max(1,int(math.ceil(side)))
    grid=np.array([(x,y) for x in np.linspace(-side/2+.5,side/2-.5,width) for y in np.linspace(-side/2+.5,side/2-.5,width)])
    centers=[grid,rng.uniform(-max(0.,side/2-.5),max(0.,side/2-.5),size=(64,2))]
    if len(p)>1:
        chosen=rng.integers(len(p),size=(64,2));centers.append((p[chosen[:,0],:2]+p[chosen[:,1],:2])/2)
    best=None;score=None
    for xy in np.concatenate(centers):
        if time.process_time()>=deadline:raise search.BudgetExpired
        for angle in (0.,math.pi/4):
            candidate=np.r_[xy,angle];gaps=square_gaps(candidate,p)
            extent=.5*(abs(math.cos(angle))+abs(math.sin(angle)))
            boundary=side/2-np.abs(xy)-extent
            quality=min(float(gaps.min()) if len(gaps) else float('inf'),float(boundary.min()))
            secondary=-float(xy@xy)
            if score is None or (quality,secondary)>score:best=candidate;score=(quality,secondary)
    return np.vstack((p,best)),{'minimum_numeric_gap':score[0],'inserted_pose':best.tolist()}


def cluster_reinsert(poses,side,rng,count=3,deadline=float('inf')):
    p=np.asarray(poses,dtype=float);count=min(count,len(p));anchor=int(rng.integers(len(p)))
    selected=np.argsort(np.linalg.norm(p[:,:2]-p[anchor,:2],axis=1))[:count]
    q=np.delete(p,selected,axis=0);insertions=[]
    for _ in selected:
        q,event=insert_one(q,side,rng,deadline);insertions.append(event)
    return q,{'removed':selected.tolist(),'insertions':insertions}


def adjacent_transfer(source_poses,target_n,side,rng,deadline=float('inf')):
    p=np.asarray(source_poses,dtype=float).copy()
    if abs(len(p)-target_n)!=1:raise ValueError('Transfer requires neighboring counts')
    if len(p)>target_n:
        # Boundary deletion and interior deletion lead to different topologies.
        selected=int(np.argmax(np.max(np.abs(p[:,:2]),axis=1))) if rng.random()<.5 else int(rng.integers(len(p)))
        return np.delete(p,selected,axis=0),{'source_n':len(p),'deleted':selected}
    q,event=insert_one(p,side,rng,deadline);return q,{'source_n':len(p),**event}


def run_structures(instance,seed,cpu_seconds,checkpoint_path,progress_callback=None):
    if instance['family']!='squares_in_square':raise ValueError('Only unit squares in a square')
    started=time.process_time();deadline=started+cpu_seconds;rng=np.random.default_rng(seed);path=Path(checkpoint_path)
    state=json.loads(path.read_text()) if path.exists() else None
    if not state or 'best_poses' not in state:
        state=search.run_search(instance,seed,min(1.,cpu_seconds/5),checkpoint_path)
    best=np.asarray(state['best_poses']);size=float(state['best_size']);initial=size
    previous=state.get('total_operators',state.get('operators',{}));prior=state.get('total_search_cpu_seconds',0.)
    if state.get('search_method')==VERSION and state.get('seed')==seed:rng.bit_generator.state=state['rng_state']
    operators={};history=[];events=[]
    iteration=int(state.get('iteration',0)) if state.get('search_method')==VERSION else 0
    neighbors=instance.get('square_neighbor_states',[])
    choices=instance.get('square_structural_operators',['corner_partition','coherent_band','cluster_reinsert','fixed_angle_lp']+(['adjacent_transfer'] if neighbors else []))
    def save():
        result={'instance_id':instance['id'],'status':'numerical_candidate','seed':seed,'search_method':VERSION,
                'objective':size,'best_size':size,'best_poses':best.tolist(),'round_start_objective':initial,'objective_gain':initial-size,
                'witness':search._polygon_witness(best,'unit_square',size,'square',4,instance),'iteration':iteration,
                'operators':operators,'total_operators':search._merge_operator_stats(previous,operators),'history':history,
                'structural_events':events[-100:],'rng_state':rng.bit_generator.state,'cpu_seconds':time.process_time()-started,
                'total_search_cpu_seconds':prior+time.process_time()-started,'contact_signature':{'method':VERSION}}
        search.atomic_json(path,result)
        if progress_callback:progress_callback(result)
        return result
    save()
    try:
        while time.process_time()<deadline-.05:
            operator=choices[iteration%len(choices)];before=size;attempt=time.process_time();event={}
            if operator=='corner_partition':proposal,event=corner_rebuild(best,size,rng)
            elif operator=='coherent_band':proposal,event=coherent_band(best,rng)
            elif operator=='cluster_reinsert':proposal,event=cluster_reinsert(best,size,rng,deadline=deadline)
            elif operator=='adjacent_transfer':
                source=neighbors[int(rng.integers(len(neighbors)))];proposal,event=adjacent_transfer(source['best_poses'],len(best),source['best_size'],rng,deadline)
                event['source_instance_id']=source['source_instance_id'];event['source_sha256']=source['source_sha256']
            elif operator=='fixed_angle_lp':proposal=best.copy()
            else:raise ValueError(operator)
            proposal=search._polygon_lp(proposal,'unit_square',size,'square',4,deadline,trust=.15)
            candidate=search._polygon_repair(proposal,'unit_square','square',4)
            if candidate is not None and candidate[1]<size:
                best,size=candidate;history.append({'operator':operator,'objective':size,'iteration':iteration})
            stats=operators.setdefault(operator,{'attempts':0,'improvements':0,'cpu_seconds':0.,'size_gain':0.})
            stats['attempts']+=1;stats['improvements']+=int(size<before);stats['size_gain']+=before-size;stats['cpu_seconds']+=time.process_time()-attempt
            events.append({'operator':operator,'iteration':iteration,'accepted':size<before,**event});iteration+=1;save()
    except search.BudgetExpired:pass
    return save()
