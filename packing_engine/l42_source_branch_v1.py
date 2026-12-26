"""Independent source-topology polishing branch; use only in accounted workers."""
from __future__ import annotations
import json,hashlib,math,time
from fractions import Fraction
from pathlib import Path
import numpy as np
from .search import BudgetExpired,atomic_json
from .l_container_search_v1 import repair,fixed_angle_lp,witness

VERSION='l42-source-branch-v1'
ARMS=('existing_incumbent_control','source_branch_fixed_angles','source_branch_octant_snap_then_fixed_angle')

def checked_json(description):
    raw=Path(description['path']).read_bytes()
    if hashlib.sha256(raw).hexdigest()!=description['sha256']:raise ValueError('Immutable source hash mismatch')
    return json.loads(raw)

def poses_from_witness(value):
    return np.array([[float(Fraction(o['x'])),float(Fraction(o['y'])),math.atan2(float(Fraction(o['rotation']['sin'])),float(Fraction(o['rotation']['cos'])))] for o in value['objects']])

def snapped(poses):
    out=np.array(poses,copy=True);out[:,2]=np.rint(out[:,2]/(math.pi/4))*(math.pi/4)
    return out

def accept_branch(candidate,branch_size,global_objective):
    """A branch improvement is retained even when it is worse than the fallback."""
    branch_improved=candidate<branch_size
    return branch_improved,branch_improved and Fraction(format(float(candidate),'.17g'))<Fraction(global_objective)


def run_source_branch(instance,seed,cpu_seconds,checkpoint_path,progress_callback=None):
    started=time.process_time();deadline=started+cpu_seconds;arm=instance['l42_branch_arm']
    if arm not in ARMS or instance['n']!=42:raise ValueError('Explicit42-case source branch arm required')
    source=checked_json(instance['l42_fallback_witness']);diagnostic=checked_json(instance['l42_source_diagnostic'])
    if source['n']!=42 or diagnostic['detected_count']!=42 or len(diagnostic['hypothesis_poses'])!=42:raise ValueError('Source count mismatch')
    source_poses=poses_from_witness(source);global_poses=source_poses.copy();global_witness=source
    branch=None;branch_size=math.inf;initial_branch_size=None;initialization_failure=None
    rng=np.random.default_rng(seed);iteration=0;prior_cpu=0.;path=Path(checkpoint_path)
    if path.exists():
        state=json.loads(path.read_text())
        if state.get('instance_id')!=instance['id'] or state.get('arm')!=arm or state.get('input_hashes')!=[instance['l42_fallback_witness']['sha256'],instance['l42_source_diagnostic']['sha256']]:raise ValueError('Checkpoint identity mismatch')
        global_witness=state['witness'];global_poses=np.array(state['best_poses']);iteration=state['iteration'];prior_cpu=state.get('total_search_cpu_seconds',0.)
        if state.get('branch_best_poses') is not None:branch=np.array(state['branch_best_poses']);branch_size=state['branch_best_size']
        initial_branch_size=state.get('initial_branch_size')
        if state.get('seed')==seed:rng.bit_generator.state=state['rng_state']
    round_start=global_witness['container']['side'];operators={};history=[];events=[]
    def save():
        value=global_witness['container']['side']
        out={'method':VERSION,'instance_id':instance['id'],'seed':seed,'arm':arm,'iteration':iteration,'witness':global_witness,
             'objective':float(Fraction(value)),'best_size':float(Fraction(value)),'best_poses':global_poses.tolist(),
             'round_start_objective':float(Fraction(round_start)),'round_start_objective_exact':round_start,
             'objective_gain_exact':str(Fraction(round_start)-Fraction(value)),'objective_gain':float(Fraction(round_start)-Fraction(value)),
             'branch_best_poses':None if branch is None else branch.tolist(),'branch_best_size':None if branch is None else branch_size,
             'initial_branch_size':initial_branch_size,'initialization_failure':initialization_failure,
             'source_uncertified_nominal_size':diagnostic['estimated_container_S'],'source_prior_certified_objective':source['container']['side'],
             'operators':operators,'history':history[-500:],'events':events[-100:],'rng_state':rng.bit_generator.state,
             'input_hashes':[instance['l42_fallback_witness']['sha256'],instance['l42_source_diagnostic']['sha256']],
             'cpu_seconds':time.process_time()-started,'total_search_cpu_seconds':prior_cpu+time.process_time()-started,
             'contact_signature':{'angle_histogram':np.histogram(np.mod(global_poses[:,2],2*np.pi),bins=16,range=(0,2*np.pi))[0].tolist()},
             'status':'numerical_candidate','scope':'Source topology recovery or reproduction; S<7 is an operational base, not a novelty claim'}
        atomic_json(path,out)
        if progress_callback:progress_callback(out)
        return out
    save();last_save=time.process_time()
    try:
        if branch is None:
            if time.process_time()>=deadline:raise BudgetExpired
            raw=source_poses if arm=='existing_incumbent_control' else np.asarray(diagnostic['hypothesis_poses'])
            if arm=='source_branch_octant_snap_then_fixed_angle':raw=snapped(raw)
            candidate=repair(raw)
            if candidate is None:initialization_failure='Numerical source repair failed';return save()
            branch,branch_size=candidate;initial_branch_size=branch_size
            if Fraction(format(branch_size,'.17g'))<Fraction(global_witness['container']['side']):global_poses=branch.copy();global_witness=witness(branch,branch_size)
            events.append({'stage':'branch_initialized','objective':branch_size,'worse_than_global':branch_size>float(Fraction(global_witness['container']['side']))});save()
        while time.process_time()<deadline-.03:
            before=branch_size;global_before=Fraction(global_witness['container']['side']);t=time.process_time();proposal=branch.copy()
            operator='translation_jitter_lp' if iteration%4==3 else 'fixed_angle_lp'
            if operator=='translation_jitter_lp':proposal[:,:2]+=rng.normal(0,.003,size=(len(proposal),2))
            proposal,detail=fixed_angle_lp(proposal,branch_size,deadline,trust=(.05,.15,.4)[iteration%3])
            if time.process_time()>=deadline:raise BudgetExpired
            candidate=repair(proposal)
            branch_gain=False;global_gain=False
            if candidate is not None:
                branch_gain,global_gain=accept_branch(candidate[1],branch_size,global_witness['container']['side'])
                if branch_gain:branch,branch_size=candidate
                if global_gain:global_poses=branch.copy();global_witness=witness(branch,branch_size)
            stats=operators.setdefault(operator,{'attempts':0,'improvements':0,'branch_improvements':0,'cpu_seconds':0.,'size_gain':0.})
            stats['attempts']+=1;stats['improvements']+=int(global_gain);stats['branch_improvements']+=int(branch_gain);stats['cpu_seconds']+=time.process_time()-t
            stats['size_gain']+=float(global_before-Fraction(global_witness['container']['side']))
            if branch_gain:history.append({'iteration':iteration,'operator':operator,'branch_objective':branch_size,'global_objective':float(Fraction(global_witness['container']['side'])),'global_improved':global_gain,'cpu_seconds':time.process_time()-started})
            events.append({'iteration':iteration,'operator':operator,'branch_improved':branch_gain,'global_improved':global_gain,**detail});iteration+=1
            if global_gain or time.process_time()-last_save>2:save();last_save=time.process_time()
    except BudgetExpired:events.append({'status':'process_cpu_deadline'})
    return save()
