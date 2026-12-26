"""Read-only analysis of isolated local-solver stage plans and queue results.

Usage: python -m packing_engine.analysis.local_phase_analysis STAGE
No optimizer, geometric checker, or budget writer is imported or invoked.
"""
from __future__ import annotations
import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
from fractions import Fraction as F
import hashlib
import itertools
import json
from pathlib import Path
import sqlite3
import statistics
import time

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / 'results/local_solver_phase'
REPORTS = ROOT / 'reports/local_solver_phase'
MEANINGFUL = F(1, 10**10)


def read(path):
    return json.loads(Path(path).read_text())


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def compare(source, start, final):
    source, start, final = map(F, (source, start, final))
    best = min(source, start)
    return {'source_exact': str(source), 'converted_start_exact': str(start),
            'final_exact': str(final), 'gain_vs_source_exact': str(source-final),
            'gain_vs_start_exact': str(start-final), 'relative_gain_exact': str((best-final)/best),
            'strict_gain': final < best, 'meaningful_gain': (best-final)/best >= MEANINGFUL,
            'recovery_only': final < start and final >= source,
            'regression_vs_source': final > source}


def summary(values):
    values = [v for v in values if isinstance(v, (float, int))]
    return {'count': len(values), 'min': min(values), 'median': statistics.median(values),
            'max': max(values)} if values else {'count': 0}


def diagnostics(result):
    data = result.get('local_solver_v2', {})
    events = data.get('events', [])
    soft = [e for e in events if e.get('stage') == 'soft']
    lp = [e for e in events if e.get('stage') in ('lp', 'soft_cleanup_lp')]
    return {'available': bool(data), 'counters': data.get('counters', {}),
            'retained_event_count': len(events), 'event_limit': data.get('event_limit'),
            'tail_only': len(events) >= data.get('event_limit', 500),
            'soft_status_tail': dict(Counter(str(e.get('solver', {}).get('status')) for e in soft)),
            'soft_solver_tail': {k: summary([e.get('solver', {}).get(k) for e in soft])
                                 for k in ('nit', 'nfev', 'njev', 'gradient_infinity_norm')},
            'lp_selected_alpha_tail': dict(Counter(str(e.get('selected_alpha')) for e in lp)),
            'lp_tail': {k: summary([e.get(k) for e in lp]) for k in
                        ('actual_trust', 'requested_trust', 'predicted_full_gain',
                         'actual_repaired_gain', 'full_repair_expansion', 'selected_repair_expansion',
                         'actual_predicted_ratio', 'proposal_max_coordinate_displacement')},
            'stage_cpu_overlap_note': data.get('diagnostic_cpu_scope',
                'Original baseline lacks instrumented substage CPU; operator CPU is inclusive.'),
            'original_backtracking_totals': result.get('backtracking_total'),
            'operators': result.get('operators', {})}


def certificate_index(base):
    """Small metadata scan confined to this phase, never historical certificates."""
    index = defaultdict(list)
    for path in base.rglob('*certificate*.json'):
        try:
            cert = read(path)
        except (OSError, ValueError):
            continue
        key = cert.get('candidate_witness_sha256')
        if key:
            index[key].append((path, cert))
    return index


def proof_for(index, witness_hash, job, source_hash):
    for path, cert in index.get(witness_hash, []):
        if (cert.get('valid') is True and cert.get('algorithm_scoring_eligible') is True
                and cert.get('source_witness_sha256') == source_hash
                and cert.get('converted_start_witness_sha256') == job['payload']['converted_start_witness_sha256']
                and cert.get('primary', {}).get('witness_sha256') == witness_hash
                and cert.get('independent_integer', {}).get('witness_sha256') == witness_hash):
            return {'path': str(path.relative_to(ROOT)), 'sha256': sha(path), 'certificate': cert}
    return None


def certification_costs(db, manifest):
    """Count each actually queued proof once, including failed/retried attempts."""
    jobs = []
    for job_id in sorted({entry['job_id'] for entry in manifest}):
        attempts = [dict(a) for a in db.execute(
            'SELECT id,status,measured_cpu,charged_cpu,error FROM attempts WHERE job_id=?', (job_id,))]
        state = db.execute('SELECT status FROM jobs WHERE id=?', (job_id,)).fetchone()
        jobs.append({'job_id': job_id, 'status': state['status'] if state else 'missing',
                     'measured_cpu': sum(a['measured_cpu'] for a in attempts),
                     'charged_cpu': sum(a['charged_cpu'] for a in attempts), 'attempts': attempts})
    return jobs


def target_label(target, source):
    if F(target) == F(source):return 'source_bound_including_equality_not_strict_improvement'
    if F(target) == F(source)*(1-MEANINGFUL):return 'primary_relative_1e-10'
    return 'descriptive_relative_' + str((F(source)-F(target))/F(source))


def analyze(stage):
    begun = time.process_time()
    if not stage or Path(stage).name != stage:
        raise ValueError('Stage must be a simple plan name')
    plan_path = BASE / 'plans' / (stage + '.json')
    plan = read(plan_path)
    db = sqlite3.connect(f'file:{BASE / "queue.sqlite3"}?mode=ro', uri=True)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA query_only=ON')
    db.execute('BEGIN')  # Consistent live-queue snapshot; no database writes.
    rows, failures, issues = [], [], []
    for job in plan['jobs']:
        state = db.execute('SELECT status FROM jobs WHERE id=?', (job['job_id'],)).fetchone()
        attempts = [dict(a) for a in db.execute(
            'SELECT * FROM attempts WHERE job_id=? ORDER BY started,id', (job['job_id'],))]
        complete = [a for a in attempts if a['status'] == 'completed' and a['result']]
        result = json.loads(complete[-1]['result']) if complete else {}
        measured = sum(a['measured_cpu'] for a in attempts)
        charged = sum(a['charged_cpu'] for a in attempts)
        statuses = dict(Counter(a['status'] for a in attempts))
        for a in attempts:
            if a['status'] not in ('completed', 'running'):
                failures.append({k: a[k] for k in ('id', 'job_id', 'status', 'error', 'measured_cpu', 'charged_cpu')})
        row = {'job_id': job['job_id'], 'case_id': job['case_id'], 'arm': job['arm'],
               'replica': job['replica'], 'seed': job['seed'],
               'status': state['status'] if state else 'missing_job',
               'allocation_cpu': job['allocation'], 'attempt_count': len(attempts),
               'attempt_status_counts': statuses, 'measured_process_cpu': measured,
               'charged_cpu': charged, 'search_cpu': result.get('cpu_seconds'),
               'source_radius_exact': job['source_radius_exact'],
               'converted_radius_exact': job['converted_radius_exact'],
               'actual_start_binding_valid': result.get('actual_start_witness_sha256') ==
                   job['payload']['converted_start_witness_sha256'],
               'endpoint_status': 'unavailable', 'certified_comparison': None,
               'numerical_comparison': None, 'target_times': [], 'diagnostics': diagnostics(result)}
        source = read(Path(job['input_dir']) / 'source_witness.json')
        source_hash = digest(source)
        manifest_path = BASE / 'runs' / job['payload']['id'] / 'verification_requests.json'
        manifest = read(manifest_path) if manifest_path.exists() else []
        row['verification_requests'] = manifest
        row['certificate_jobs'] = certification_costs(db, manifest)
        # Restrict proof reuse to this run's manifest. Endpoint/target aliases
        # may share a job, but another arm's equal endpoint is not its CPU bill.
        certs = defaultdict(list)
        for entry in manifest:
            path = Path(entry['certificate_path'])
            if path.exists():
                cert = read(path)
                if cert.get('candidate_witness_sha256') == entry['witness_sha256']:
                    certs[entry['witness_sha256']].append((path, cert))
                else:issues.append({'job': job['job_id'], 'error': 'Manifest/certificate hash mismatch'})
        if result.get('witness'):
            witness = result['witness'];whash = digest(witness)
            objective = str(F(witness['container']['radius']))
            row['witness_sha256'] = whash
            row['numerical_comparison'] = compare(job['source_radius_exact'], job['converted_radius_exact'], objective)
            proof = proof_for(certs, whash, job, source_hash)
            if proof and row['actual_start_binding_valid']:
                cert_objective = proof['certificate']['primary']['objective']
                if F(cert_objective) != F(objective):
                    issues.append({'job': job['job_id'], 'error': 'Certificate objective mismatch'})
                else:
                    row['certified_comparison'] = compare(job['source_radius_exact'], job['converted_radius_exact'], objective)
                    row['endpoint_status'] = 'independently_certified'
                    row['certificate_reference'] = {k: proof[k] for k in ('path', 'sha256')}
            if row['endpoint_status'] == 'unavailable':
                row['endpoint_status'] = 'numerical_candidate_pending_certificate'
        hits = result.get('local_solver_v2', {}).get('target_hits', result.get('phase_target_hits', {}))
        for target in job['payload'].get('local_solver_targets', []):
            hit = hits.get(target)
            terminal = row['status'] in ('completed', 'failed', 'cancelled', 'abandoned')
            record = {'target_exact': target, 'target_label': target_label(target, job['source_radius_exact']),
                      'right_censored': True if terminal else None,
                      'observation_cpu_seconds': measured if terminal else None,
                      'observation_cpu_scope': 'aggregate_measured_process_cpu',
                      'invocation_censor_cpu_seconds': result.get('cpu_seconds'),
                      'status': 'no_recorded_hit_right_censored' if terminal else 'run_incomplete',
                      'proof_cpu_measured': 0, 'proof_cpu_charged': 0}
            if hit:
                process_clock = hit.get('process_cpu_seconds')
                hit_clock = process_clock if process_clock is not None else hit.get('invocation_cpu_seconds')
                record.update(recorded_hit=hit, status='numerical_hit_pending_proof', right_censored=None,
                              observation_cpu_seconds=None, pending_hit_cpu_seconds=hit_clock,
                              first_hit_process_cpu_seconds=process_clock,
                              first_hit_invocation_cpu_seconds=hit.get('invocation_cpu_seconds'),
                              observation_cpu_scope='process_cpu' if process_clock is not None else 'invocation_only_startup_unknown')
                path = Path(hit['witness_path'])
                witness = read(path) if path.exists() else None
                matching = (witness is not None and digest(witness) == hit.get('witness_sha256')
                            and F(witness['container']['radius']) <= F(target))
                proof = proof_for(certs, hit.get('witness_sha256'), job, source_hash) if matching else None
                if proof and row['actual_start_binding_valid']:
                    record.update(status='independently_certified_hit', right_censored=False,
                                  observation_cpu_seconds=hit_clock,
                                  certificate_reference={k: proof[k] for k in ('path', 'sha256')})
                    proof_path = (ROOT / proof['path']).resolve()
                    proof_jobs = {entry['job_id'] for entry in manifest
                                  if Path(entry['certificate_path']).resolve() == proof_path}
                    costs = [c for c in row['certificate_jobs'] if c['job_id'] in proof_jobs]
                    record.update(proof_job_ids=sorted(proof_jobs),
                                  proof_cpu_measured=sum(c['measured_cpu'] for c in costs),
                                  proof_cpu_charged=sum(c['charged_cpu'] for c in costs))
                if not matching:issues.append({'job': job['job_id'], 'error': 'Target witness hash/bound mismatch'})
            row['target_times'].append(record)
        rows.append(row)
    db.rollback();db.close()
    paired = []
    for left, right in itertools.combinations(plan['arms'], 2):
        for case in plan['cases']:
            for replica in range(plan['replicas']):
                a = next(r for r in rows if (r['case_id'], r['replica'], r['arm']) == (case, replica, left))
                b = next(r for r in rows if (r['case_id'], r['replica'], r['arm']) == (case, replica, right))
                pair = {'case_id': case, 'replica': replica, 'left': left, 'right': right,
                        'strict': 'unresolved', 'meaningful': 'unresolved', 'numerical_strict': 'unresolved'}
                compatible = (a['seed'] == b['seed'] and a['allocation_cpu'] == b['allocation_cpu']
                              and a['source_radius_exact'] == b['source_radius_exact']
                              and a['converted_radius_exact'] == b['converted_radius_exact'])
                pair['paired_design_valid'] = compatible
                if not compatible:issues.append({'pair': pair.copy(), 'error': 'Unequal paired design'})
                for field, output in [('numerical_comparison', 'numerical_strict'), ('certified_comparison', 'strict')]:
                    if compatible and a[field] and b[field]:
                        x, y = F(a[field]['final_exact']), F(b[field]['final_exact'])
                        pair[output] = 'left_wins' if x < y else 'right_wins' if y < x else 'tie'
                        if output == 'strict':
                            scale = min(F(a['source_radius_exact']), F(a['converted_radius_exact']))
                            pair['relative_endpoint_difference_exact'] = str((y-x)/scale)
                            pair['meaningful'] = pair['strict'] if abs(y-x)/scale >= MEANINGFUL else 'tie_within_threshold'
                pair['targets'] = []
                for x, y in zip(a['target_times'], b['target_times']):
                    item = {'target_label': x['target_label'], 'left_status': x['status'],
                            'right_status': y['status'], 'time_outcome': 'unresolved',
                            'left_hit_process_cpu': x.get('first_hit_process_cpu_seconds'),
                            'right_hit_process_cpu': y.get('first_hit_process_cpu_seconds'),
                            'left_proof_cpu': x['proof_cpu_measured'], 'right_proof_cpu': y['proof_cpu_measured']}
                    if compatible and x['status'] == y['status'] == 'independently_certified_hit':
                        # Older profile records have only invocation timing.
                        if x.get('first_hit_process_cpu_seconds') is not None and y.get('first_hit_process_cpu_seconds') is not None:
                            tx, ty = x['first_hit_process_cpu_seconds'], y['first_hit_process_cpu_seconds'];scope='process_cpu'
                        else:
                            tx, ty = x.get('first_hit_invocation_cpu_seconds'), y.get('first_hit_invocation_cpu_seconds');scope='invocation_only_startup_unknown'
                        if tx is not None and ty is not None:
                            item.update(time_outcome='left_faster' if tx < ty else 'right_faster' if ty < tx else 'tie',
                                        comparison_cpu_scope=scope, left_time=tx, right_time=ty)
                    elif x['right_censored'] is True and y['right_censored'] is True:
                        item['time_outcome'] = 'both_censored_no_speed_ranking'
                    elif x['status'] == 'independently_certified_hit' and y['right_censored'] is True:
                        item['time_outcome'] = 'left_success_right_censored'
                    elif y['status'] == 'independently_certified_hit' and x['right_censored'] is True:
                        item['time_outcome'] = 'right_success_left_censored'
                    pair['targets'].append(item)
                paired.append(pair)
    arms = {}
    for arm in plan['arms']:
        group = [r for r in rows if r['arm'] == arm]
        eligible = [r for r in group if r['certified_comparison']]
        arms[arm] = {'planned': len(group), 'statuses': dict(Counter(r['status'] for r in group)),
                     'certified_endpoints': len(eligible),
                     'strict_certified_gains': sum(r['certified_comparison']['strict_gain'] for r in eligible),
                     'meaningful_certified_gains': sum(r['certified_comparison']['meaningful_gain'] for r in eligible),
                     'recovery_only': sum(r['certified_comparison']['recovery_only'] for r in eligible),
                     'measured_process_cpu': sum(r['measured_process_cpu'] for r in group),
                     'charged_cpu': sum(r['charged_cpu'] for r in group),
                     'search_cpu': sum(r['search_cpu'] or 0 for r in group)}
        unique_proofs = {c['job_id']: c for r in group for c in r['certificate_jobs']}
        arms[arm].update(certificate_job_count=len(unique_proofs),
                         certificate_measured_cpu=sum(c['measured_cpu'] for c in unique_proofs.values()),
                         certificate_charged_cpu=sum(c['charged_cpu'] for c in unique_proofs.values()),
                         certificate_failed_attempts=sum(a['status'] not in ('completed','running') for c in unique_proofs.values() for a in c['attempts']))
        target_counts = defaultdict(Counter)
        for row in group:
            for target in row['target_times']:target_counts[target['target_label']][target['status']] += 1
        arms[arm]['target_outcomes_all_planned'] = {k:dict(v) for k,v in target_counts.items()}
    return {'version': 'local-phase-analysis-v2', 'stage': stage,
            'generated_at': datetime.now(timezone.utc).isoformat(), 'plan_path': str(plan_path.relative_to(ROOT)),
            'plan_sha256': sha(plan_path), 'database_read_only': True, 'geometry_rechecked': False,
            'meaningful_relative_threshold_exact': str(MEANINGFUL),
            'threshold_policy': '>=1e-10 is a practical effect flag; strict exact inequalities remain separately reported.',
            'time_policy': 'First saved hit, not guaranteed first mathematical crossing. A pending numerical hit has unknown proof status and is NOT treated as a no-hit right-censor. Terminal no-hit runs are right-censored; running runs are incomplete. Process CPU is used only when explicitly recorded; old invocation-only records never receive inferred startup. Proof CPU is separate and deduplicated by manifest job ID; do not sum per-target proof costs when the proof is shared. Source-bound equality is not strict improvement. Only primary1e-10 target is automatically queued; other hits need an identical already-proved witness or remain descriptive.',
            'stage_cpu_note': 'Nested soft cleanup LP is included in soft CPU; never add overlapping substage totals. Tail diagnostics may omit early events.',
            'rows': rows, 'paired': paired, 'arms': arms, 'failures': failures, 'issues': issues,
            'per_n': {case: [r for r in rows if r['case_id'] == case] for case in plan['cases']},
            'analysis_cpu_seconds': time.process_time()-begun}


def render(report):
    lines = [f'# Local-solver stage {report["stage"]}', '', report['threshold_policy'], '',
             'These are paired fixed-start experiments, not public-record novelty assessments. '
             'Uncertified numerical endpoints do not count as algorithm gains.', '',
             '| Arm | Planned | Certified | Strict gains | Meaningful gains | Search CPU | Charged search CPU | Measured proof CPU | Charged proof CPU |',
             '|---|---:|---:|---:|---:|---:|---:|---:|---:|']
    for arm, row in report['arms'].items():
        lines.append(f'| {arm} | {row["planned"]} | {row["certified_endpoints"]} | {row["strict_certified_gains"]} | {row["meaningful_certified_gains"]} | {row["search_cpu"]:.4f} | {row["charged_cpu"]:.4f} | {row["certificate_measured_cpu"]:.4f} | {row["certificate_charged_cpu"]:.4f} |')
    lines += ['', '| Case | Replica | Arm | Status | Exact gain vs source | Endpoint |', '|---|---:|---|---|---|---|']
    for row in report['rows']:
        gain = (row['certified_comparison'] or {}).get('gain_vs_source_exact', 'pending')
        lines.append(f'| {row["case_id"]} | {row["replica"]} | {row["arm"]} | {row["status"]} | {gain} | {row["endpoint_status"]} |')
    lines += ['', 'Paired outcomes (left versus right):', '']
    for left, right in itertools.combinations(report['arms'], 2):
        group = [p for p in report['paired'] if (p['left'], p['right']) == (left, right)]
        lines.append(f'- {left} versus {right}: strict {dict(Counter(p["strict"] for p in group))}; meaningful {dict(Counter(p["meaningful"] for p in group))}; numerical only {dict(Counter(p["numerical_strict"] for p in group))}.')
        target_counts = defaultdict(Counter)
        for pair in group:
            for target in pair['targets']:target_counts[target['target_label']][target['time_outcome']] += 1
        for target, counts in target_counts.items():lines.append(f'  - {target}: {dict(counts)}.')
    lines += ['', 'Target outcomes include every planned run:', '']
    for arm, row in report['arms'].items():
        for target, counts in row['target_outcomes_all_planned'].items():
            lines.append(f'- {arm}, {target}: {counts}.')
    lines += ['', f'Failed/abandoned attempts: {len(report["failures"])}; metadata issues: {len(report["issues"])}. All planned cases remain in denominators.', '',
              report['time_policy'], '', report['stage_cpu_note'], '',
              'Full JSON preserves per-case L-BFGS status/nit/nfev/gradient summaries, LP trust/alpha/model and repair diagnostics, exact comparisons, failed attempts and target censoring.', '',
              f'Analysis CPU: {report["analysis_cpu_seconds"]:.6f}s.']
    return '\n'.join(lines)+'\n'


def main():
    parser = argparse.ArgumentParser(description=__doc__);parser.add_argument('stage');args = parser.parse_args()
    report = analyze(args.stage);REPORTS.mkdir(parents=True, exist_ok=True)
    for suffix in ('.json', '.md'):
        previous = REPORTS / (args.stage + suffix)
        if previous.exists():
            archived = REPORTS / 'history' / args.stage / (sha(previous) + suffix)
            archived.parent.mkdir(parents=True, exist_ok=True)
            if not archived.exists():archived.write_bytes(previous.read_bytes())
    (REPORTS/(args.stage+'.json')).write_text(json.dumps(report, indent=2)+'\n')
    (REPORTS/(args.stage+'.md')).write_text(render(report))
    print(json.dumps({'stage': args.stage, 'arms': report['arms'], 'issues': len(report['issues']),
                      'analysis_cpu_seconds': report['analysis_cpu_seconds']}))


if __name__ == '__main__':
    main()
