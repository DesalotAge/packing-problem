"""Versioned, numerical annular-wave operator; independent certificates required.

Uses frozen circle kernels. Checkpoints preserve incumbent, paired phase schedule,
and pending stage data; a killed polish stage is restarted, never accepted partly.
"""
from __future__ import annotations
import json, math, time
from pathlib import Path
import numpy as np
from .search import (BudgetExpired, _energy, _soft_polish, _linear_polish,
                     _feasible, _witness, atomic_json)
from .geometry import contact_signature

VERSION='annular-search-v1'

def deform(points, radius, amplitude, width, mode, phase):
    """Smooth angular rotation of unit-circle centers; preserves each radius."""
    if width<=0 or mode<1: raise ValueError('Positive width and mode required')
    p=np.array(points,dtype=float,copy=True)
    if amplitude==0:return p
    rho=np.linalg.norm(p,axis=1)
    q=np.clip((rho-(radius-1-width))/width,0.,1.)
    selected=(q>0)&(rho>0)
    theta=np.arctan2(p[selected,1],p[selected,0])
    delta=amplitude/rho[selected]*q[selected]**2*(3-2*q[selected])*np.sin(mode*theta+phase)
    c,s=np.cos(delta),np.sin(delta);x=p[selected,0].copy();y=p[selected,1].copy()
    p[selected,0]=c*x-s*y;p[selected,1]=s*x+c*y
    return p


def run_annular(instance,seed,cpu_seconds,checkpoint_path,progress_callback=None):
    started=time.process_time();deadline=started+float(cpu_seconds);path=Path(checkpoint_path)
    if instance.get('family')!='circles_in_circle':raise ValueError('Unit circles in circle only')
    state=json.loads(path.read_text())
    if state.get('instance_id')!=instance['id']:raise ValueError('Checkpoint instance mismatch')
    best=np.asarray(state['best_points'],dtype=float);size=float(state['best_size']);n=int(instance['n'])
    if best.shape!=(n,2) or any(str(o['r'])!='1' for o in state['witness']['objects']):raise ValueError('Unit-circle checkpoint required')
    radii=np.ones(n);rng=np.random.default_rng(seed)
    resumed=state.get('search_method')==VERSION and state.get('seed')==seed
    if resumed:rng.bit_generator.state=state['rng_state']
    modes=state['mode_order'] if resumed else [int(x) for x in rng.permutation([3,6,9,12])]
    iteration=state.get('iteration',0) if resumed else 0
    pending=state.get('pending_attempt') if resumed else None
    events=[];history=[];prior_cpu=state.get('total_search_cpu_seconds',0.)
    amplitude=float(instance['annular_amplitude']);width=float(instance['annular_width']);initial=size
    initial_points=best.copy();stats={'attempts':0,'improvements':0,'cpu_seconds':0.,'size_gain':0.}
    total_previous=state.get('annular_total_attempts',0) if resumed else 0
    def save():
        result={'status':'numerical_candidate','search_method':VERSION,'instance_id':instance['id'],'seed':seed,
                'objective':size,'witness':_witness(best,radii,size,'circles_in_circle',['1']*n),
                'round_start_objective':initial,'objective_gain':initial-size,'best_points':best.tolist(),'best_size':size,
                'iteration':iteration,'rng_state':rng.bit_generator.state,'mode_order':modes,'pending_attempt':pending,
                'history':history,'annular_events':events,'annular_total_attempts':total_previous+stats['attempts'],
                'operators':{'annular_wave':dict(stats)},'cpu_seconds':time.process_time()-started,
                'total_search_cpu_seconds':prior_cpu+time.process_time()-started,
                'contact_signature':contact_signature(best,radii,size,'circles_in_circle'),
                'coordinates_unchanged':bool(np.array_equal(best,initial_points)),
                'annular_amplitude':amplitude,'annular_width':width}
        atomic_json(path,result)
        if progress_callback:progress_callback(result)
        return result
    save()
    while time.process_time()<deadline-.08:
        attempt_start=time.process_time();before=size
        if pending is None:
            pending={'iteration':iteration,'mode':modes[iteration%len(modes)],'phase':float(rng.uniform(0,2*math.pi)),
                     'amplitude':amplitude,'width':width,'stage':'deformed'}
            p=deform(best,size,amplitude,width,pending['mode'],pending['phase'])
            pending['proposal']=p.tolist();pending['perturbation_norm']=float(np.linalg.norm(p-best))
            pending['max_radial_error']=float(np.max(np.abs(np.linalg.norm(p,axis=1)-np.linalg.norm(best,axis=1))))
            pending['pre_soft_overlap']=float(_energy(p.ravel(),radii,size,'circles_in_circle',deadline)[0])
            save()
        event={k:v for k,v in pending.items() if k!='proposal'}
        try:
            p=np.asarray(pending['proposal'])
            if pending['stage']=='deformed':
                p=_soft_polish(p,radii,size*(1-2e-5),'circles_in_circle',min(deadline,time.process_time()+1.2))
                pending['post_soft_overlap']=float(_energy(p.ravel(),radii,size,'circles_in_circle',deadline)[0])
                pending['proposal']=p.tolist();pending['stage']='soft_complete';save()
            # LP sees the overlap-aware current extent. A subsequent repair is mandatory.
            p,raw_size=_linear_polish(p,radii,size,'circles_in_circle',min(deadline,time.process_time()+1.2),trust=.05)
            repaired=_feasible(p,radii,'circles_in_circle')
            event.update({k:v for k,v in pending.items() if k!='proposal'});event['stage']='lp_complete'
            if repaired is not None:
                pp,ss=repaired;event['repaired_objective']=ss
                if ss<size:
                    best,size=pp,ss;stats['improvements']+=1;stats['size_gain']+=before-size
                    history.append({'iteration':iteration,'operator':'annular_wave','objective':size,'cpu_seconds':time.process_time()-started})
        except BudgetExpired:
            event.update({k:v for k,v in pending.items() if k!='proposal'});event['stage']='deadline_'+pending['stage']
        event['gain']=before-size;event['cpu_seconds']=time.process_time()-attempt_start;events.append(event)
        stats['attempts']+=1;stats['cpu_seconds']+=event['cpu_seconds'];iteration+=1;pending=None;save()
    return save()
