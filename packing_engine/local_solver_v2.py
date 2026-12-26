"""Instrumented, isolated local-solver arms for equal unit circles in a circle.

Numerical diagnostics are not feasibility certificates. Each invocation must run
in a fresh, single-thread worker. The existing scheduler owns hard CPU limits.
No original solver module or checkpoint input is modified by this module.
"""
from __future__ import annotations

from collections import Counter, deque
from fractions import Fraction
import json
import hashlib
from pathlib import Path
import time
import numpy as np

from . import search
from .lp_backtracking_v1 import select_interpolant

VERSION = 'local-solver-v2'
ARMS = ('baseline', 'adaptive_trust', 'soft_lp', 'soft_target_relaxed')
BASELINE_TARGET_SHRINKAGE = 2e-5
RELAXED_TARGET_SHRINKAGE = 2e-7
DEFAULT_OPERATORS = ('linear_polish', 'compression', 'linear_polish',
                     'contact_mutation', 'boundary_rearrangement',
                     'perturb_polish', 'anneal', 'remove_reinsert')


def adapt_trust(multiplier, alpha, predicted_gain, actual_gain):
    """Dimensionless update; thresholds concern numerical progress, not proof."""
    ratio = actual_gain / (alpha * predicted_gain) if alpha > 0 and predicted_gain > 0 else None
    if actual_gain <= 0 or alpha < .25:
        factor, reason = .5, 'no_gain_or_short_step'
    elif ratio is not None and ratio > .75 and alpha >= .5:
        factor, reason = 1.5, 'good_model_agreement'
    elif ratio is not None and ratio < .25:
        factor, reason = .5, 'poor_model_agreement'
    else:
        factor, reason = 1., 'retain'
    return min(4., max(1. / 256., multiplier * factor)), ratio, reason


def _finite(value):
    if value is None:return None
    value = float(value)
    return value if np.isfinite(value) else None


def _solver_summary(result):
    if result is None:return {'returned': False}
    data = {'returned': True}
    for key in ('status', 'nit', 'nfev', 'njev'):
        value = getattr(result, key, None)
        data[key] = int(value) if value is not None else None
    data.update(success=bool(getattr(result, 'success', False)),
                message=str(getattr(result, 'message', '')),
                objective=_finite(getattr(result, 'fun', None)))
    jac = getattr(result, 'jac', None)
    if jac is not None:data['gradient_infinity_norm'] = _finite(np.max(np.abs(jac)))
    return data


def _validate(instance):
    if search._family(instance) != 'circles_in_circle' or instance.get('radii_mode', 'equal') != 'equal':
        raise ValueError('local-solver-v2 supports equal unit circles in circles only')
    if any(Fraction(str(r)) != 1 for r in instance.get('radii', ['1'])):
        raise ValueError('Packed radii must be exactly one')
    if Fraction(str(instance.get('object_radius', '1'))) != 1:
        raise ValueError('Packed object radius must be exactly one')
    witness = instance.get('initial_witness') or instance.get('witness')
    path = instance.get('coordinates_path') or instance.get('seed_path')
    if witness is None and path and Path(path).is_file():witness = json.loads(Path(path).read_text())
    if witness and any(Fraction(str(o.get('r', '1'))) != 1 for o in witness['objects']):
        raise ValueError('Numerical source must describe unit circles')


def run_local_solver(instance, seed, cpu_seconds, checkpoint_path, progress_callback=None):
    """Drop-in worker route; arm chosen by instance['local_solver_arm'].

    baseline reproduces v1's exhaustive 13-alpha feasible selection. The other
    arms isolate trust adaptation, LP cleanup, or a milder soft target. The
    same explicit operator list is used for every arm. Soft cleanup has a
    per-call cap of min(0.5 CPU seconds, 10% remaining invocation time).
    """
    started = time.process_time();deadline = started + max(0., float(cpu_seconds))
    _validate(instance)
    arm = instance.get('local_solver_arm', 'baseline')
    if arm not in ARMS:raise ValueError('Unknown local solver arm: ' + str(arm))
    operators = tuple(instance.get('search_operators') or DEFAULT_OPERATORS)
    if not operators or any(x not in DEFAULT_OPERATORS for x in operators):
        raise ValueError('Only the existing circle operators are supported')
    adaptive = arm == 'adaptive_trust'
    cleanup = arm == 'soft_lp'
    target_shrinkage = RELAXED_TARGET_SHRINKAGE if arm == 'soft_target_relaxed' else BASELINE_TARGET_SHRINKAGE
    targets=[str(Fraction(str(value))) for value in instance.get('local_solver_targets',[])]
    if len(targets)>20 or len(set(targets))!=len(targets) or any(Fraction(t)<=0 for t in targets):
        raise ValueError('At most 20 distinct positive target radii are supported')
    settings={'version':VERSION,'arm':arm,'operators':list(operators),'targets':targets,
              'backtracking_powers':list(range(13)),'trust_multiplier_bounds':[1./256.,4.],
              'adaptive_absolute_trust_bounds':[1e-6,.2],
              'soft_options':{'maxiter':120,'ftol':1e-15,'gtol':1e-9,'maxls':25},
              'requested_soft_target_shrinkage':BASELINE_TARGET_SHRINKAGE,
              'actual_soft_target_shrinkage':target_shrinkage,
              'cleanup_max_cpu_seconds':.5,'cleanup_remaining_cpu_fraction':.1}
    path = Path(checkpoint_path);previous = {};trust_multiplier = 1.;target_hits={}
    if path.is_file():
        state = json.loads(path.read_text())
        if state.get('instance_id') == instance['id'] and state.get('seed') == seed:
            saved = state.get('local_solver_v2', {})
            if saved.get('settings') == settings:
                previous = saved.get('total_counters', {})
                trust_multiplier = float(saved.get('trust_multiplier', 1.))
                target_hits = saved.get('target_hits',{})
    if not 1. / 256. <= trust_multiplier <= 4.:raise ValueError('Invalid saved trust multiplier')
    counters = Counter();events = deque(maxlen=500)
    original_linear = search._linear_polish;original_soft = search._soft_polish
    original_linprog = search.linprog;original_minimize = search.minimize

    def emit(event):
        event['elapsed_cpu_seconds'] = time.process_time() - started
        events.append(event)
        counters[event['stage'] + '_calls'] += 1
        counters[event['stage'] + '_cpu_seconds'] += event['cpu_seconds']
        status = event.get('solver', {}).get('status')
        counters[event['stage'] + '_status_' + str(status)] += 1
        for key in ('nit','nfev','njev'):
            value=event.get('solver',{}).get(key)
            if value is not None:counters[event['stage']+'_'+key] += value
        if event.get('solver',{}).get('success'):counters[event['stage']+'_solver_successes'] += 1
        energy=event.get('solver',{}).get('objective')
        if event['stage']=='soft' and energy is not None:counters['soft_final_energy_sum'] += energy
        if event.get('deadline_interrupted'):counters[event['stage'] + '_deadline_interruptions'] += 1

    def linear(points, radii, size, family, lp_deadline, trust=.05, stage='lp'):
        nonlocal trust_multiplier
        local_start = time.process_time();limit = min(deadline, lp_deadline)
        requested_trust = float(trust)
        actual_trust = min(.2, max(1e-6, requested_trust * trust_multiplier)) if adaptive else requested_trust
        solver_result = None
        def capture(*args, **kwargs):
            nonlocal solver_result
            solver_result = original_linprog(*args, **kwargs)
            return solver_result
        event = {'stage': stage, 'before_size': float(size), 'requested_trust': requested_trust,
                 'actual_trust': actual_trust, 'trust_multiplier_before': trust_multiplier}
        try:
            if time.process_time() >= limit:raise search.BudgetExpired
            search.linprog = capture
            try:proposal, raw_size = original_linear(points, radii, size, family, limit, actual_trust)
            finally:search.linprog = original_linprog
            picked, picked_size, selection = select_interpolant(points, proposal, radii, size, family, limit, True)
            event.update(selection)
            predicted = float(size - raw_size);actual = float(size - picked_size)
            alpha = selection['selected_alpha']
            event.update(lp_raw_size=float(raw_size), predicted_full_gain=predicted,
                         actual_repaired_gain=actual,
                         proposal_max_coordinate_displacement=float(np.max(np.abs(proposal-points))),
                         full_repair_expansion=None if selection['full_repaired_size'] is None else selection['full_repaired_size']-float(raw_size),
                         selected_repair_expansion=float(picked_size)-(float(size)-alpha*predicted))
            counters['lp_interpolants'] += len(selection['interpolants'])
            if actual > 0:counters[stage + '_improvements'] += 1
            if alpha > 0 and alpha < 1:counters[stage + '_shortened_steps'] += 1
            if selection['full_repaired_size'] is not None and selection['full_repaired_size'] >= size and actual > 0:
                counters[stage + '_full_rejection_rescued'] += 1
            next_multiplier, ratio, reason = adapt_trust(trust_multiplier, alpha, predicted, actual)
            event.update(actual_predicted_ratio=ratio, trust_update=reason if adaptive else 'disabled')
            if adaptive:trust_multiplier = next_multiplier
            event['trust_multiplier_after'] = trust_multiplier
            return picked, picked_size
        except search.BudgetExpired:
            event['deadline_interrupted'] = True
            raise
        finally:
            event.update(solver=_solver_summary(solver_result),cpu_seconds=time.process_time()-local_start)
            emit(event)

    def soft(points, radii, size, family, soft_deadline, iterations=120):
        local_start = time.process_time();limit = min(deadline, soft_deadline)
        # Frozen caller supplies incumbent*(1-2e-5). Reconstruct that incumbent
        # only in the isolated target arm; preserve baseline argument bits.
        actual_size = size/(1-BASELINE_TARGET_SHRINKAGE)*(1-target_shrinkage) if arm == 'soft_target_relaxed' else size
        solver_result = None;event = {'stage':'soft','target_size':float(actual_size),
            'requested_size':float(size),'actual_size':float(actual_size),
            'requested_relative_shrinkage':BASELINE_TARGET_SHRINKAGE,
            'actual_relative_shrinkage':target_shrinkage,
            'requested_relative_factor':1-BASELINE_TARGET_SHRINKAGE,
            'actual_relative_factor':1-target_shrinkage,'maxiter':iterations}
        def capture(*args, **kwargs):
            nonlocal solver_result
            solver_result = original_minimize(*args, **kwargs)
            return solver_result
        try:
            if time.process_time() >= limit:raise search.BudgetExpired
            search.minimize = capture
            try:polished = original_soft(points, radii, actual_size, family, limit, iterations)
            finally:search.minimize = original_minimize
            # Baseline/adaptive-only add no geometry evaluations after L-BFGS.
            if not cleanup:return polished
            remaining = limit - time.process_time()
            if remaining <= .03:
                event['cleanup_status'] = 'insufficient_cpu'
                return polished
            repaired = search._feasible(polished, radii, family)
            if repaired is None:
                event['cleanup_status'] = 'repair_failed'
                return polished
            safe, safe_size = repaired
            event['soft_repaired_size'] = float(safe_size)
            cleanup_limit = min(limit,time.process_time()+min(.5,.1*remaining))
            try:picked,picked_size = linear(safe,radii,safe_size,family,cleanup_limit,stage='soft_cleanup_lp')
            except search.BudgetExpired:
                event['cleanup_status'] = 'deadline'
                return polished
            event['cleanup_gain'] = float(safe_size-picked_size)
            if picked_size < safe_size:
                event['cleanup_status'] = 'improved';counters['soft_cleanup_accepted'] += 1
                return picked
            event['cleanup_status'] = 'no_gain'
            return polished
        except search.BudgetExpired:
            event['deadline_interrupted'] = True
            raise
        finally:
            event.update(solver=_solver_summary(solver_result),cpu_seconds=time.process_time()-local_start)
            emit(event)

    def progress(result):
        # These are numerical first-hit candidates only. The queued independent
        # checker decides whether a target was rigorously achieved.
        bound=Fraction(result['witness']['container']['radius'])
        for index,target in enumerate(targets):
            if target in target_hits or bound>Fraction(target):continue
            hit_path=path.parent/(path.stem+f'.target-{seed}-{index}.json')
            witness=result['witness']
            digest=hashlib.sha256(json.dumps(witness,sort_keys=True,separators=(',',':')).encode()).hexdigest()
            if hit_path.exists():
                old_witness=json.loads(hit_path.read_text())
                old_digest=hashlib.sha256(json.dumps(old_witness,sort_keys=True,separators=(',',':')).encode()).hexdigest()
                if old_digest!=digest:raise ValueError('Refusing to overwrite a different target witness')
            else:search.atomic_json(hit_path,witness)
            target_hits[target]={'witness_path':str(hit_path),'witness_sha256':digest,
                'target_exact':target,'candidate_bound_exact':str(bound),
                'invocation_cpu_seconds':time.process_time()-started,
                'total_search_cpu_seconds':result.get('total_search_cpu_seconds'),
                'iteration':result.get('iteration'),
                'initial_incumbent':not bool(counters),'status':'pending independent geometry verification'}
        result['search_method'] = VERSION
        result['local_solver_v2'] = {'version':VERSION,'arm':arm,'operators':list(operators),
            'settings':settings,'target_hits':target_hits,
            'trust_multiplier':trust_multiplier,'counters':dict(counters),
            'total_counters':{k:previous.get(k,0)+counters.get(k,0) for k in previous.keys()|counters.keys()},
            'events':list(events),'event_limit':events.maxlen,
            'diagnostic_cpu_scope':'Soft-call CPU includes nested cleanup LP; stage CPU totals overlap and must not be added.',
            'validation':'Numerical diagnostics only; exact verification is required.'}
        search.atomic_json(path,result)
        if progress_callback:progress_callback(result)
    payload=dict(instance);payload['search_operators']=list(operators)
    search._linear_polish=linear;search._soft_polish=soft
    try:
        return search.run_search(payload,seed,max(0.,deadline-time.process_time()),checkpoint_path,progress)
    finally:
        search._linear_polish=original_linear;search._soft_polish=original_soft
        search.linprog=original_linprog;search.minimize=original_minimize
