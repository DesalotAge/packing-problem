"""Same-PID isolated replay for one ordinary, already reserved scheduler attempt.

The scheduler calls exec_replay after closing its worker database connection.
The process replaces itself with Python -I; no child or second pool is created.
Only copied, hash-pinned numerical modules are importable as packing_engine.
Installed NumPy/SciPy are reused: this is Python/module and filesystem isolation,
not a fresh operating system or a new dependency installation.
"""
from __future__ import annotations
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import resource
import signal
import sys
import time
import traceback

THREAD_ENV = ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS',
              'NUMEXPR_NUM_THREADS', 'VECLIB_MAXIMUM_THREADS', 'BLIS_NUM_THREADS')


def atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + f'.{os.getpid()}.tmp')
    temporary.write_text(json.dumps(value, indent=2, sort_keys=True) + '\n')
    os.replace(temporary, path)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def checked_relative(name):
    relative = Path(name)
    if relative.is_absolute() or '..' in relative.parts or not relative.parts:
        raise ValueError('Replay input must be a relative bundle filename')
    return relative


def search_allowance(allocation, limits, used_cpu, requested=16, proof_reserve=5):
    soft, hard = limits
    cap = math.floor(allocation) - 1
    if (soft == resource.RLIM_INFINITY or hard == resource.RLIM_INFINITY
            or not 0 < soft <= hard <= cap):
        raise ValueError('Replay requires inherited finite limits below its reservation')
    seconds = min(float(requested), soft - used_cpu - proof_reserve)
    if not math.isfinite(seconds) or seconds < 0.25:
        raise RuntimeError('Insufficient inherited CPU allowance for search and proofs')
    return seconds


def prepare_context(db_path, job, root):
    """Write only dispatch metadata; never claim a job or start another process."""
    root = Path(root).resolve()
    if job['kind'] != 'isolated_replay':
        raise ValueError('Explicit isolated_replay job required')
    spec = job['instance']['isolated_replay']
    if sha(__file__) != spec['runner_sha256']:
        raise ValueError('Queued isolated runner identity changed')
    source = Path(spec['source_bundle'])
    if not source.is_absolute():
        source = root / source
    source = source.resolve()
    for name, expected in spec['input_sha256'].items():
        path = (source / checked_relative(name)).resolve()
        if not path.is_relative_to(source) or sha(path) != expected:
            raise ValueError('Replay input hash or path mismatch: ' + name)
    limits = resource.getrlimit(resource.RLIMIT_CPU)
    search_allowance(job['allocation'], limits, time.process_time(),
                     spec.get('search_cpu_seconds', 16))
    context = {
        'job': job, 'root': str(root), 'db_path': str(Path(db_path).resolve()),
        'source_bundle': str(source), 'pid_before_exec': os.getpid(),
        'limits_before_exec': list(limits), 'cpu_before_exec': time.process_time(),
        'output': str(root / 'results' / 'attempt_payloads' / (job['attempt_id'] + '.json')),
        'run_directory': str(root / 'results' / 'isolated_replays' / job['id'] / job['attempt_id']),
        'runner_sha256': sha(__file__),
    }
    path = root / 'results' / 'replay_contexts' / (job['attempt_id'] + '.json')
    atomic_json(path, context)
    return path


def exec_replay(db_path, job, root):
    context = prepare_context(db_path, job, root)
    environment = dict(os.environ)
    for name in THREAD_ENV:
        environment[name] = '1'
    # -I ignores PYTHONPATH, the user site and the current working directory.
    os.execve(sys.executable,
              [sys.executable, '-I', str(Path(__file__).resolve()), '--context', str(context)],
              environment)
    raise AssertionError('execve unexpectedly returned')


def load_checker(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run_context(context_path):
    """Runs only in the exec-replaced worker; writes the normal attempt payload."""
    context = json.loads(Path(context_path).read_text())
    cpu_at_isolated_entry = time.process_time()
    result = None
    error = None
    try:
        if not sys.flags.isolated or not sys.flags.ignore_environment or not sys.flags.no_user_site:
            raise RuntimeError('Python isolated mode is required')
        if cpu_at_isolated_entry < context['cpu_before_exec']:
            raise RuntimeError('Process CPU clock did not carry across exec')
        if os.getpid() != context['pid_before_exec']:
            raise RuntimeError('Replay must keep the reserved worker PID')
        if sha(__file__) != context['runner_sha256']:
            raise RuntimeError('Replay runner changed across exec')
        limits = resource.getrlimit(resource.RLIMIT_CPU)
        if list(limits) != context['limits_before_exec']:
            raise RuntimeError('Inherited CPU limit changed across exec')
        signal.signal(signal.SIGXCPU, signal.SIG_DFL)
        for name in THREAD_ENV:
            if os.environ.get(name) != '1':
                raise RuntimeError('Numerical threads must be fixed at one')

        def forbid_children(event, arguments):
            if event in ('os.fork', 'os.forkpty', 'os.posix_spawn', 'os.system', 'subprocess.Popen'):
                raise RuntimeError('Isolated replay cannot create unreserved child processes')
        sys.addaudithook(forbid_children)
        if any(name == 'packing_engine' or name.startswith('packing_engine.') for name in sys.modules):
            raise RuntimeError('Repository numerical modules were imported before isolation')
        job = context['job']
        settings = job['instance']['isolated_replay']
        source = Path(context['source_bundle'])
        run = Path(context['run_directory'])
        run.mkdir(parents=True, exist_ok=False)
        for name, expected in settings['input_sha256'].items():
            relative = checked_relative(name)
            raw = (source / relative).read_bytes()
            if hashlib.sha256(raw).hexdigest() != expected:
                raise RuntimeError('Source changed between dispatch and replay: ' + name)
            destination = run / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(raw)
        os.chdir(run)
        package_root = run / 'frozen_code'
        sys.path.insert(0, str(package_root))
        from packing_engine import lp_backtracking_v1, search, geometry
        import numpy
        import scipy
        module_paths = {m.__name__: str(Path(m.__file__).resolve())
                        for m in (lp_backtracking_v1, search, geometry, numpy, scipy)}
        if any(not Path(module_paths[name]).is_relative_to(package_root)
               for name in ('packing_engine.lp_backtracking_v1', 'packing_engine.search', 'packing_engine.geometry')):
            raise RuntimeError('Numerical engine did not load from the isolated frozen copy')
        experiment = json.loads((run / 'experiment.json').read_text())
        original_job = experiment['job']
        if original_job['seed'] != settings['expected_original_seed']:
            raise RuntimeError('Replay seed binding mismatch')
        state = json.loads((run / 'numerical_start_snapshot.json').read_text())
        state.update(instance_id=original_job['instance_id'], seed=-1, iteration=0,
                     pilot_source_checkpoint_sha256=original_job['snapshot_sha256'])
        checkpoint = run / 'replay_checkpoint.json'
        atomic_json(checkpoint, state)
        allowance = search_allowance(job['allocation'], limits, time.process_time(),
                                     settings.get('search_cpu_seconds', 16))
        numerical_start = time.process_time()
        search_result = lp_backtracking_v1.run_backtracking(
            original_job['payload'], original_job['seed'], allowance, str(checkpoint))
        numerical_cpu = time.process_time() - numerical_start
        witness = search_result['witness']
        atomic_json(run / 'replay_search_result.json', search_result)
        atomic_json(run / 'replay_witness.json', witness)
        canonical = json.loads((run / 'instance.json').read_text())
        primary = load_checker(run / 'check_certificate.py', 'isolated_primary_checker')
        independent = load_checker(run / 'independent_circle_checker.py', 'isolated_integer_checker')
        certificate = primary.verify_instance(witness, canonical)
        integer_certificate = independent.check(witness, expected_n=settings['expected_n'])
        if not (certificate['valid'] and certificate['canonical_binding_valid']
                and integer_certificate['valid']
                and certificate['witness_sha256'] == integer_certificate['witness_sha256']):
            raise RuntimeError('Isolated replay did not produce an independently valid canonical witness')
        atomic_json(run / 'replay_primary_certificate.json', certificate)
        atomic_json(run / 'replay_integer_certificate.json', integer_certificate)
        from fractions import Fraction as F
        target = json.loads((run / 'witness.json').read_text())
        previous = json.loads((run / 'prior_exact_source_witness.json').read_text())
        value = F(witness['container']['radius'])
        result = {
            'isolated_replay': True, 'valid': True, 'canonical_binding_valid': True,
            'instance_id': canonical['id'], 'objective': float(value),
            'objective_exact': str(value), 'witness': witness,
            'witness_sha256': certificate['witness_sha256'],
            'numerical_cpu_seconds': numerical_cpu, 'requested_search_cpu_seconds': allowance,
            'reproduces_improvement_over_exact_start': value < F(previous['container']['radius']),
            'matches_or_improves_saved_target_bound': value <= F(target['container']['radius']),
            'exact_saved_witness_reproduced': witness == target,
            'pid_before_exec': context['pid_before_exec'], 'pid_after_exec': os.getpid(),
            'cpu_before_exec': context['cpu_before_exec'], 'cpu_at_isolated_entry': cpu_at_isolated_entry,
            'inherited_cpu_limits': list(limits), 'python_isolated': sys.flags.isolated,
            'python_ignore_environment': sys.flags.ignore_environment,
            'python_no_user_site': sys.flags.no_user_site, 'module_paths': module_paths,
            'installed_library_versions': {'numpy': numpy.__version__, 'scipy': scipy.__version__},
            'run_directory': str(run), 'input_sha256': settings['input_sha256'],
            'runner_sha256': context['runner_sha256'], 'novelty_verified': False,
            'scope': 'Fresh isolated Python/module state and directory; existing installed NumPy/SciPy reused. CPU stopping may change the final iterate. No new record classification.',
        }
        atomic_json(run / 'replay_evidence.json', {k: v for k, v in result.items() if k != 'witness'})
    except BaseException:
        error = traceback.format_exc()
    atomic_json(context['output'], {'result': result, 'cpu': time.process_time(), 'error': error})
    return 0 if error is None else 1


if __name__ == '__main__':
    if len(sys.argv) != 3 or sys.argv[1] != '--context':
        raise SystemExit('Usage: isolated_replay.py --context DISPATCH.json')
    raise SystemExit(run_context(sys.argv[2]))
