"""Joint translation/rotation nonlinear polish with selected rotating SAT branches.

Numerical only: every result must pass the independent verifier. This optional
module is deliberately separate from the frozen screening search engine.
"""
from __future__ import annotations
import json, math, time
from pathlib import Path
import numpy as np
from scipy.optimize import minimize
from .geometry import convex_parts
from .search import (_polygon_kind,_polygon_container,_polygon_repair,_polygon_witness,
                     _polygon_parts, BudgetExpired, atomic_json, run_search, _merge_operator_stats)


def _rotate(v,angle):
    c,s=math.cos(angle),math.sin(angle)
    return np.asarray(v)@np.array([[c,s],[-s,c]])


def _perp(v):return np.stack((-np.asarray(v)[...,1],np.asarray(v)[...,0]),axis=-1)


class RotatingSAT:
    def __init__(self,poses,kind,container_kind,container_sides,deadline):
        self.n=len(poses);self.local=convex_parts(kind);self.container=container_kind
        self.sides=container_sides;self.deadline=deadline;self.branches=[];self.cache_x=None
        parts=_polygon_parts(poses,kind)
        for i in range(self.n):
            for j in range(i):
                for a_index,a in enumerate(parts[i]):
                    for b_index,b in enumerate(parts[j]):
                        best=None
                        for owner,index,polygon in [(i,a_index,a),(j,b_index,b)]:
                            for edge_index,(v,w) in enumerate(zip(polygon,np.roll(polygon,-1,axis=0))):
                                axis=_perp(w-v);axis/=np.linalg.norm(axis)
                                for sign in (-1,1):
                                    normal=axis*sign;gap=float(np.min(b@normal)-np.max(a@normal))
                                    if best is None or gap>best[0]:
                                        local_edge=self.local[index][(edge_index+1)%len(self.local[index])]-self.local[index][edge_index]
                                        local_axis=_perp(local_edge);local_axis/=np.linalg.norm(local_axis)
                                        best=(gap,owner,local_axis*sign)
                        self.branches.append((i,j,a_index,b_index,best[1],best[2]))
        self.flat_local=np.concatenate(self.local)

    def evaluate(self,x):
        if time.process_time()>=self.deadline:raise BudgetExpired
        if self.cache_x is not None and np.array_equal(x,self.cache_x):return self.cache
        poses=x[:-1].reshape(self.n,3);size=x[-1];rows=[];jac=[]
        offsets=[[ _rotate(part,p[2]) for part in self.local] for p in poses]
        for i,j,a_index,b_index,owner,local_axis in self.branches:
            axis=_rotate(local_axis,poses[owner,2]);axis_prime=_perp(axis)
            aa=offsets[i][a_index];bb=offsets[j][b_index]
            ia=int(np.argmax(aa@axis));ib=int(np.argmin(bb@axis))
            av=aa[ia];bv=bb[ib];difference=poses[j,:2]-poses[i,:2]+bv-av
            row=np.zeros(len(x));row[3*i:3*i+2]=-axis;row[3*j:3*j+2]=axis
            row[3*i+2]-=np.dot(axis,_perp(av));row[3*j+2]+=np.dot(axis,_perp(bv))
            row[3*owner+2]+=np.dot(axis_prime,difference)
            rows.append(float(np.dot(axis,difference)));jac.append(row)
        for i,p in enumerate(poses):
            for offset in np.concatenate(offsets[i]):
                vertex=p[:2]+offset;angle_derivative=_perp(offset)
                if self.container=='circle':
                    norm=np.linalg.norm(vertex);normal=vertex/max(norm,1e-30)
                    row=np.zeros(len(x));row[3*i:3*i+2]=-normal;row[3*i+2]=-np.dot(normal,angle_derivative);row[-1]=1
                    rows.append(size-norm);jac.append(row)
                else:
                    if self.container=='square':normals=[(np.array([1.,0.]),.5),(np.array([-1.,0.]),.5),(np.array([0.,1.]),.5),(np.array([0.,-1.]),.5)]
                    else:normals=[(np.array([math.cos((j+.5)*2*math.pi/self.sides),math.sin((j+.5)*2*math.pi/self.sides)]),1/(2*math.tan(math.pi/self.sides))) for j in range(self.sides)]
                    for normal,factor in normals:
                        row=np.zeros(len(x));row[3*i:3*i+2]=-normal;row[3*i+2]=-np.dot(normal,angle_derivative);row[-1]=factor
                        rows.append(size*factor-np.dot(normal,vertex));jac.append(row)
        self.cache_x=np.array(x,copy=True);self.cache=(np.asarray(rows),np.asarray(jac));return self.cache

    def values(self,x):return self.evaluate(x)[0]
    def gradient(self,x):return self.evaluate(x)[1]


def polish_once(poses,size,kind,container_kind,container_sides,deadline,trust=.2):
    problem=RotatingSAT(poses,kind,container_kind,container_sides,deadline)
    x=np.r_[poses.ravel(),size];gradient=np.zeros(len(x));gradient[-1]=1
    bounds=[(value-trust,value+trust) for value in x[:-1]]+[(max(size-trust,.01),size+trust)]
    latest=[x.copy()]
    def callback(point):
        latest[0]=point.copy()
        if time.process_time()>=deadline:raise BudgetExpired
    try:
        result=minimize(lambda p:p[-1],x,jac=lambda p:gradient,method='SLSQP',
                        constraints=[{'type':'ineq','fun':problem.values,'jac':problem.gradient}],bounds=bounds,
                        callback=callback,options={'maxiter':100,'ftol':1e-11,'disp':False})
        latest[0]=result.x
    except BudgetExpired:pass
    return latest[0][:-1].reshape(-1,3)


def run_nonlinear(instance,seed,cpu_seconds,checkpoint_path,start_state=None,progress_callback=None):
    started=time.process_time();deadline=started+cpu_seconds;rng=np.random.default_rng(seed)
    if instance['n']>20:raise ValueError('Joint-angle SLSQP is restricted to n<=20')
    kind=_polygon_kind(instance);container_kind,container_sides=_polygon_container(instance)
    if start_state is None and Path(checkpoint_path).is_file():
        candidate=json.loads(Path(checkpoint_path).read_text())
        if candidate.get('instance_id')==instance['id']:start_state=candidate
    warmed=False
    if start_state is None or 'best_poses' not in start_state:
        warmed=True
        start_state=run_search(instance,seed,min(1.,max(.01,cpu_seconds*.2)),checkpoint_path)
    if start_state.get('seed')==seed and 'rng_state' in start_state:rng.bit_generator.state=start_state['rng_state']
    prior_cpu=0. if warmed else float(start_state.get('total_search_cpu_seconds',start_state.get('cpu_seconds',0.)))
    previous_operators=start_state.get('total_operators',start_state.get('operators',{}))
    best=np.asarray(start_state['best_poses'],dtype=float);best_size=float(start_state['best_size']);initial=best_size
    history=[];iteration=0;operators={}
    def save():
        result={'status':'numerical_candidate','instance_id':instance['id'],'seed':seed,'objective':best_size,
                'round_start_objective':initial,'objective_gain':initial-best_size,'best_size':best_size,'best_poses':best.tolist(),
                'witness':_polygon_witness(best,kind,best_size,container_kind,container_sides,instance),
                'operators':operators,'total_operators':_merge_operator_stats(previous_operators,operators),
                'total_search_cpu_seconds':prior_cpu+time.process_time()-started,
                'contact_signature':{'angle_histogram':np.histogram(np.mod(best[:,2],2*np.pi),bins=24,range=(0,2*np.pi))[0].tolist()},
                'history':history,'iteration':iteration,'cpu_seconds':time.process_time()-started,
                'method':'joint_angle_slsqp_rotating_sat','rng_state':rng.bit_generator.state}
        atomic_json(checkpoint_path,result)
        if progress_callback:progress_callback(result)
        return result
    save()
    while time.process_time()<deadline-.015:
        operator='joint_angle_slsqp' if iteration%3!=2 else 'perturbed_joint_angle_slsqp'
        before=best_size;attempt=time.process_time();proposal=best.copy()
        if iteration%3==2:
            selected=rng.choice(len(best),size=max(1,len(best)//3),replace=False)
            proposal[selected,:2]+=rng.normal(0,.008,size=(len(selected),2));proposal[selected,2]+=rng.normal(0,.04,size=len(selected))
        try:proposal=polish_once(proposal,best_size,kind,container_kind,container_sides,deadline)
        except BudgetExpired:break
        candidate=_polygon_repair(proposal,kind,container_kind,container_sides)
        if candidate and candidate[1]<best_size:
            best,best_size=candidate;history.append({'operator':operator,'objective':best_size,'cpu_seconds':time.process_time()-started})
        stat=operators.setdefault(operator,{'attempts':0,'improvements':0,'cpu_seconds':0.,'size_gain':0.})
        stat['attempts']+=1;stat['cpu_seconds']+=time.process_time()-attempt
        if best_size<before:stat['improvements']+=1;stat['size_gain']+=before-best_size
        iteration+=1;save()
    return save()
