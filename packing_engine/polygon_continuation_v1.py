"""Versioned polygon scale/penalty continuation, separate from adopted engines.

Each stage optimizes poses AND container size at its explicit shape scale. Only
unit-scale canonical objects can replace the incumbent. Output is a numerical
candidate until verify_output (or the ordinary certification queue) accepts it.
No monkeypatches, worker routes, source files, or campaign inputs are changed.
"""
from __future__ import annotations
import json,math,os,time
from pathlib import Path
for _key in ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','NUMEXPR_NUM_THREADS','VECLIB_MAXIMUM_THREADS'):
    os.environ.setdefault(_key,'1')
import numpy as np
from scipy.optimize import minimize
from .geometry import convex_parts
from .search import BudgetExpired,_polygon_kind,_polygon_container,_polygon_repair,_polygon_witness,_polygon_lp,atomic_json

VERSION='polygon-continuation-v1'
DEFAULT_SCALES=(.75,.85,.93,.98,1.)
DEFAULT_PENALTIES=(100.,400.,1600.,6400.,25600.)

def perp(v):return np.stack((-np.asarray(v)[...,1],np.asarray(v)[...,0]),axis=-1)
def rotate(v,angle):
    c,s=math.cos(angle),math.sin(angle)
    return np.asarray(v)@np.array([[c,s],[-s,c]])

class SoftPolygonEnergy:
    """Piecewise-differentiable SAT penetration and exact-vertex wall penalties.

Every convex-piece pair contributes its minimum translational penetration.
Axes and extremal vertices are reselected on EVERY evaluation, so branches may
change during a stage. This is a nonsmooth penalty optimizer, not a certificate.
"""
    def __init__(self,n,kind,container_kind,container_sides,size_reference,scale,penalty,deadline):
        if not 0<scale<=1 or penalty<=0 or size_reference<=0:raise ValueError('Invalid continuation parameters')
        if container_kind not in ('circle','square','polygon'):raise ValueError('Convex containers only')
        self.n=n;self.scale=scale;self.penalty=penalty;self.reference=size_reference;self.deadline=deadline
        self.local=[np.asarray(p)*scale for p in convex_parts(kind)]
        self.local_axes=[]
        for part in self.local:
            edges=np.roll(part,-1,axis=0)-part;axes=perp(edges);axes/=np.linalg.norm(axes,axis=1)[:,None]
            self.local_axes.append(np.concatenate([axes,-axes]))
        self.container_kind=container_kind
        if container_kind=='square':self.normals=np.array([[1.,0.],[-1.,0.],[0.,1.],[0.,-1.]]);self.apothem=.5
        elif container_kind=='polygon':
            if container_sides not in (3,4,5,6,8):raise ValueError('Unsupported regular container')
            self.normals=np.column_stack([np.cos((np.arange(container_sides)+.5)*2*np.pi/container_sides),np.sin((np.arange(container_sides)+.5)*2*np.pi/container_sides)])
            self.apothem=1/(2*math.tan(math.pi/container_sides))
        self.evaluations=0;self.last_terms=None

    def evaluate(self,x):
        if time.process_time()>=self.deadline:raise BudgetExpired
        x=np.asarray(x,dtype=float);poses=x[:-1].reshape(self.n,3);size=x[-1]
        offsets=[[rotate(p,pose[2]) for p in self.local] for pose in poses]
        axes=[[rotate(a,pose[2]) for a in self.local_axes] for pose in poses]
        grad=np.zeros_like(x);gposes=grad[:-1].reshape(self.n,3);pair_energy=0.;wall_energy=0.
        for i in range(self.n):
            for j in range(i):
                if time.process_time()>=self.deadline:raise BudgetExpired
                delta=poses[j,:2]-poses[i,:2]
                for ai,a in enumerate(offsets[i]):
                    for bi,b in enumerate(offsets[j]):
                        normals=np.concatenate([axes[i][ai],axes[j][bi]])
                        aa=a@normals.T;bb=b@normals.T
                        ia=aa.argmax(axis=0);ib=bb.argmin(axis=0)
                        gaps=delta@normals.T+bb[ib,np.arange(len(normals))]-aa[ia,np.arange(len(normals))]
                        k=int(np.argmax(gaps));gap=float(gaps[k])
                        if gap>=0:continue
                        axis=normals[k];av=a[ia[k]];bv=b[ib[k]];owner=i if k<len(axes[i][ai]) else j
                        coefficient=2*gap*self.penalty;pair_energy+=gap*gap
                        gposes[i,:2]-=coefficient*axis;gposes[j,:2]+=coefficient*axis
                        gposes[i,2]-=coefficient*np.dot(axis,perp(av));gposes[j,2]+=coefficient*np.dot(axis,perp(bv))
                        gposes[owner,2]+=coefficient*np.dot(perp(axis),delta+bv-av)
            for offset in np.concatenate(offsets[i]):
                vertex=poses[i,:2]+offset;dv=perp(offset)
                if self.container_kind=='circle':
                    norm=float(np.linalg.norm(vertex));gap=norm-size
                    if gap>0:
                        normal=vertex/max(norm,1e-30);coefficient=2*gap*self.penalty;wall_energy+=gap*gap
                        gposes[i,:2]+=coefficient*normal;gposes[i,2]+=coefficient*np.dot(normal,dv);grad[-1]-=coefficient
                else:
                    gaps=vertex@self.normals.T-size*self.apothem
                    positive=np.maximum(gaps,0.);wall_energy+=float(positive@positive)
                    force=2*self.penalty*(positive@self.normals)
                    gposes[i,:2]+=force;gposes[i,2]+=float(force@dv);grad[-1]-=2*self.penalty*self.apothem*float(positive.sum())
        grad[-1]+=1/self.reference
        value=size/self.reference+self.penalty*(pair_energy+wall_energy)
        self.evaluations+=1;self.last_terms={'pair_penalty_unweighted':pair_energy,'wall_penalty_unweighted':wall_energy,'size':float(size)}
        return float(value),grad


def optimize_stage(poses,size,kind,container_kind,container_sides,reference,scale,penalty,deadline,maxiter=80):
    """One actual joint xy/angle/size optimization; interrupted stages keep accepted iterates."""
    problem=SoftPolygonEnergy(len(poses),kind,container_kind,container_sides,reference,scale,penalty,deadline)
    x=np.r_[np.asarray(poses).ravel(),size];latest=x.copy();initial_value=None;status='deadline';iterations=0
    def callback(point):
        nonlocal latest,iterations
        latest=np.asarray(point).copy();iterations+=1
        if time.process_time()>=deadline:raise BudgetExpired
    bounds=[]
    for px,py,angle in poses:bounds.extend([(px-1.,px+1.),(py-1.,py+1.),(angle-.4,angle+.4)])
    bounds.append((max(.01,.4*reference),1.2*reference))
    try:
        initial_value=problem.evaluate(x)[0]
        result=minimize(problem.evaluate,x,jac=True,method='L-BFGS-B',bounds=bounds,callback=callback,
                        options={'maxiter':maxiter,'maxls':30,'ftol':1e-13,'gtol':1e-8})
        if np.isfinite(result.fun) and result.fun<=initial_value+1e-12:latest=result.x.copy()
        status=str(result.message)
    except BudgetExpired:pass
    # This cheap final evaluation has the SAME deadline; diagnostics are absent
    # when time is exhausted, rather than extending an optimizer's allowance.
    final_value=None;terms=None
    try:final_value=problem.evaluate(latest)[0];terms=problem.last_terms
    except BudgetExpired:pass
    return latest[:-1].reshape(-1,3),float(latest[-1]),{
        'scale':scale,'penalty':penalty,'optimizer':'L-BFGS-B','optimizer_status':status,
        'iterations':iterations,'evaluations':problem.evaluations,'initial_energy':initial_value,'final_energy':final_value,'final_terms':terms}


def rigid_finish(poses,size,kind,container_kind,container_sides,deadline,diagnostics=None):
    """Restore canonical unit shapes before constrained polishing and repair."""
    diagnostics=diagnostics if diagnostics is not None else {}
    diagnostics.update(repair_before=False,polish_method=None,polish_started=False,
                       polish_completed_before_deadline=False,repair_after=False,status='not_started')
    if time.process_time()>=deadline:raise BudgetExpired
    repaired=_polygon_repair(poses,kind,container_kind,container_sides)
    if repaired is None:diagnostics['status']='initial_repair_failed';return None
    diagnostics['repair_before']=True
    poses,size=repaired
    if time.process_time()>=deadline:diagnostics['status']='deadline_after_initial_repair';return repaired
    diagnostics['polish_started']=True
    if len(poses)<=20:
        diagnostics['polish_method']='joint_angle_slsqp'
        from .nonlinear_polygons import polish_once
        poses=polish_once(poses,size,kind,container_kind,container_sides,deadline)
    else:
        diagnostics['polish_method']='fixed_angle_lp'
        poses=_polygon_lp(poses,kind,size,container_kind,container_sides,deadline)
    if time.process_time()>=deadline:diagnostics['status']='deadline_during_polish';return repaired
    diagnostics['polish_completed_before_deadline']=True
    result=_polygon_repair(poses,kind,container_kind,container_sides)
    diagnostics['repair_after']=result is not None
    diagnostics['status']='finished' if result is not None else 'final_repair_failed'
    return result


def verify_output(result,instance):
    """Independent certification entry point; execute under a separate CPU reservation."""
    from .verify import verify_instance
    return verify_instance(result['witness'],instance)


def run_continuation(instance,seed,cpu_seconds,checkpoint_path,start_state=None,progress_callback=None):
    """Scheduler adapter. Requires a canonical existing polygon best_poses state.

    n<=50; five scale stages plus canonical rigid finish. Setting
    continuation_scales=[1,1,1,1,1] supplies a matched no-softening control.
    Penalty stages, initial perturbation and CPU shares remain identical.
    """
    started=time.process_time();deadline=started+float(cpu_seconds);path=Path(checkpoint_path)
    if not 1<=int(instance['n'])<=50:raise ValueError('Version1 supports n<=50')
    if instance['family'] not in ('squares_in_square','polygons_in_circle','polygons_in_square','polygons_in_polygon','nonconvex_in_circle','nonconvex_in_square','nonconvex_in_polygon'):raise ValueError('Unsupported polygon family/container')
    kind=_polygon_kind(instance);container_kind,container_sides=_polygon_container(instance)
    if kind not in ('unit_square','domino','right_isosceles_triangle','l_tromino',3,5,6,8):raise ValueError('Unsupported canonical shape')
    if start_state is None and path.exists():start_state=json.loads(path.read_text())
    if not start_state or start_state.get('instance_id')!=instance['id'] or 'best_poses' not in start_state:raise ValueError('Matching explicit polygon seed state required')
    best=np.asarray(start_state['best_poses'],dtype=float);best_size=float(start_state['best_size'])
    if best.shape!=(int(instance['n']),3):raise ValueError('Seed count mismatch')
    scales=tuple(map(float,instance.get('continuation_scales',DEFAULT_SCALES)));penalties=tuple(map(float,instance.get('continuation_penalties',DEFAULT_PENALTIES)))
    if len(scales)!=len(penalties) or not scales or scales[-1]!=1 or any(not 0<s<=1 for s in scales) or any(b<a for a,b in zip(scales,scales[1:])):raise ValueError('Nondecreasing scales ending exactly at1 required')
    if any(p<=0 for p in penalties):raise ValueError('Positive penalties required')
    configuration={'scales':list(scales),'penalties':list(penalties),'rigid_fraction':.3,'cycle_cpu_cap':6.,'maxiter':80}
    resumed=start_state.get('search_method')==VERSION and start_state.get('seed')==seed
    if resumed and start_state.get('continuation_configuration')!=configuration:raise ValueError('Cannot resume changed continuation settings')
    rng=np.random.default_rng(seed)
    if resumed:rng.bit_generator.state=start_state['rng_state']
    pending=start_state.get('pending_continuation') if resumed else None
    iteration=start_state.get('iteration',0) if resumed else 0
    prior_cpu=start_state.get('total_search_cpu_seconds',0.);prior_stats=start_state.get('continuation_total',{}) if resumed else {}
    initial=best_size;history=[];events=[];stats={'attempts':0,'improvements':0,'cpu_seconds':0.,'size_gain':0.}
    def save():
        result={'status':'numerical_candidate_pending_independent_verification','instance_id':instance['id'],'seed':seed,'search_method':VERSION,
         'objective':best_size,'best_size':best_size,'best_poses':best.tolist(),'witness':_polygon_witness(best,kind,best_size,container_kind,container_sides,instance),
         'round_start_objective':initial,'objective_gain':initial-best_size,'iteration':iteration,'history':history,'operators':{'polygon_continuation':dict(stats)},
         'continuation_total':{k:prior_stats.get(k,0)+v for k,v in stats.items()},'continuation_events':events[-100:],
         'pending_continuation':pending,'continuation_configuration':configuration,'rng_state':rng.bit_generator.state,
         'cpu_seconds':time.process_time()-started,'total_search_cpu_seconds':prior_cpu+time.process_time()-started,
         'contact_signature':{'angle_histogram':np.histogram(np.mod(best[:,2],2*np.pi),bins=24,range=(0,2*np.pi))[0].tolist()}}
        atomic_json(path,result)
        if progress_callback:progress_callback(result)
        return result
    save()
    while time.process_time()<deadline-.05:
        cycle_start=time.process_time();allowance=min(6.,deadline-cycle_start);cycle_deadline=min(deadline,cycle_start+allowance)
        if pending is None:
            proposal=best.copy();proposal[:,:2]+=rng.normal(0,.015,size=(len(best),2));proposal[:,2]+=rng.normal(0,.04,size=len(best))
            pending={'iteration':iteration,'stage_index':0,'poses':proposal.tolist(),'size':best_size,'reference':best_size,'stages':[],'completed_scale_one':False}
            save()
        try:
            remaining_stages=len(scales)-pending['stage_index']
            stage_share=.7*allowance/max(1,remaining_stages)
            while pending['stage_index']<len(scales) and time.process_time()<cycle_deadline-.02:
                k=pending['stage_index'];stage_started=time.process_time()
                p,L,info=optimize_stage(np.asarray(pending['poses']),pending['size'],kind,container_kind,container_sides,pending['reference'],scales[k],penalties[k],min(cycle_deadline,deadline,time.process_time()+stage_share))
                info['cpu_seconds']=time.process_time()-stage_started
                pending['poses']=p.tolist();pending['size']=L;pending['stages'].append(info);pending['stage_index']+=1
                pending['completed_scale_one']=scales[k]==1 and info['evaluations']>0;save()
            if pending['stage_index']<len(scales):break
            if not pending['completed_scale_one']:break
            pending['rigid_diagnostics']={}
            candidate=rigid_finish(np.asarray(pending['poses']),pending['size'],kind,container_kind,container_sides,min(cycle_deadline,deadline),pending['rigid_diagnostics'])
            event={'iteration':iteration,'stages':pending['stages'],'rigid_diagnostics':pending['rigid_diagnostics'],'accepted':False}
            if candidate is not None:
                p,L=candidate;event['rigid_objective']=L
                if L<best_size:
                    stats['size_gain']+=best_size-L;best,best_size=p,L;stats['improvements']+=1;event['accepted']=True
                    history.append({'iteration':iteration,'operator':'polygon_continuation','objective':best_size,'cpu_seconds':time.process_time()-started})
            stats['attempts']+=1;stats['cpu_seconds']+=time.process_time()-cycle_start;events.append(event);iteration+=1;pending=None;save()
        except BudgetExpired:break
    return save()
