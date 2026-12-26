"""Independent local-solver evaluation using unchanged exact circle checkers.

Trusted source/start proofs are hash-bound and reused; only a new candidate is
geometrically rechecked. A gain must beat both the exact source and the actual
converted start. Recovering conversion slack alone is never called progress.
This module imports no optimizer and makes no public-record novelty claim.
"""
from __future__ import annotations
import argparse,hashlib,json,os,time,types
from fractions import Fraction as F
from pathlib import Path

VERSION='local-phase-verification-v1'
PRIMARY_SHA256='178af3a751e5950c068d909ace268ca7834753d3a257897e032c3addaf8cc66b'
INTEGER_SHA256='f96f8e9416f2dc41256b2b0024fc4c86bfdedbb46b65749af9351bbb161d5236'
PROJECT=Path(__file__).resolve().parents[1]
DEFAULT_INTEGER=PROJECT/'packing_engine/independent_circle_checker.py'


def canonical_sha(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def exact(value):
    if isinstance(value,bool) or not isinstance(value,(str,int,F)):
        raise ValueError('Exact string/integer required, not a JSON float')
    return F(value)


def require(condition,message):
    if not condition:raise ValueError(message)


def canonical_problem(instance):
    n=instance.get('n');require(type(n) is int and n>=2,'Positive equal-circle case with n>=2 required')
    require(instance.get('id')==f'cci-{n}','Canonical instance ID/count mismatch')
    require(instance.get('family')=='circles_in_circle','Only circles in a circle supported')
    require(instance.get('radii_mode','equal')=='equal','Only equal unit circles supported')
    require(instance.get('objective')=='minimize' and instance.get('objective_quantity')=='container_radius','Wrong canonical objective')
    if 'radii' in instance:require(len(instance['radii'])==n and all(exact(r)==1 for r in instance['radii']),'Non-unit canonical radius')
    return ('circles_in_circle',n,'unit_radius_1','origin_centered_container','minimize_radius')


def witness_identity(witness,instance):
    """Dimensions and exact scalar parsing only, not containment/non-overlap."""
    _,n,*_=canonical_problem(instance)
    require(witness.get('family')=='circles_in_circle' and type(witness.get('n')) is int and witness['n']==n,'Witness family/count mismatch')
    require(len(witness['objects'])==n and exact(witness.get('object_radius','1'))==1,'Incorrect object count/radius')
    require(set(witness['container'])=={'radius'},'Container must be an origin-centered circle')
    radius=exact(witness['container']['radius']);require(radius>=1,'Invalid container radius')
    for obj in witness['objects']:
        require(set(obj)=={'x','y','r'} and exact(obj['r'])==1,'Objects must be exact unit disks')
        exact(obj['x']);exact(obj['y'])
    return {'witness_sha256':canonical_sha(witness),'radius_exact':str(radius),'n':n}


def bind_primary(witness,certificate,instance):
    identity=witness_identity(witness,instance);n=identity['n'];checks=certificate.get('checks',{})
    require(certificate.get('valid') is True and certificate.get('canonical_binding_valid') is True and not certificate.get('errors'),'Existing primary certificate failed')
    require(certificate.get('witness_sha256')==identity['witness_sha256'],'Existing certificate/witness canonical hash mismatch')
    require(certificate.get('instance_sha256')==canonical_sha(instance) and certificate.get('instance_id')==instance['id'],'Existing certificate/canonical instance hash mismatch')
    require(certificate.get('n')==n and certificate.get('family')=='circles_in_circle' and certificate.get('objective_name')=='container_radius','Existing certificate definition mismatch')
    require(exact(certificate['objective'])==exact(identity['radius_exact']),'Existing certificate objective mismatch')
    require(checks.get('object_pairs')==n*(n-1)//2 and checks.get('containment')==n and checks.get('dimensions')==n,'Existing certificate lacks exhaustive check counts')
    return identity


def bind_integer(witness,certificate,instance):
    identity=witness_identity(witness,instance);n=identity['n']
    require(certificate.get('valid') is True and certificate.get('witness_sha256')==identity['witness_sha256'],'Integer certificate/witness mismatch')
    require(certificate.get('n')==n and exact(certificate['object_radius_exact'])==1 and certificate.get('container_center')==['0','0'],'Integer certificate geometry mismatch')
    require(exact(certificate['objective_exact'])==exact(identity['radius_exact']),'Integer certificate objective mismatch')
    require(certificate.get('pair_checks')==n*(n-1)//2 and certificate.get('containment_checks')==n,'Integer certificate lacks exhaustive check counts')
    return identity


def _load_checker(path,expected,name):
    path=Path(path);raw=path.read_bytes();require(hashlib.sha256(raw).hexdigest()==expected,'Frozen checker file SHA256 mismatch')
    # Compile the verified bytes directly: never create a __pycache__ in a
    # prior archived dossier while importing its unchanged standalone checker.
    module=types.ModuleType(name);module.__file__=str(path)
    exec(compile(raw,str(path),'exec'),module.__dict__)
    return module


def certify_start(instance,witness,*,integer_checker_path=DEFAULT_INTEGER,primary_checker_path=None):
    """Dual-check one converted start or candidate, under caller's CPU reservation."""
    started=time.process_time();canonical_problem(instance)
    primary_checker_path=primary_checker_path or PROJECT/'packing_engine/verify.py'
    primary_module=_load_checker(primary_checker_path,PRIMARY_SHA256,'_local_phase_primary')
    integer_module=_load_checker(integer_checker_path,INTEGER_SHA256,'_local_phase_integer')
    primary=primary_module.verify_instance(witness,instance)
    try:integer=integer_module.check(witness,expected_n=instance['n'])
    except (ValueError,KeyError,TypeError,ZeroDivisionError) as error:integer={'valid':False,'error':str(error)}
    valid=bool(primary.get('valid') and primary.get('canonical_binding_valid') and integer.get('valid'))
    if valid:
        bind_primary(witness,primary,instance);bind_integer(witness,integer,instance)
    return {'version':VERSION,'valid':valid,'primary':primary,'independent_integer':integer,
            'witness_sha256':canonical_sha(witness),'instance_sha256':canonical_sha(instance),
            'checker_sha256':{'primary':PRIMARY_SHA256,'independent_integer':INTEGER_SHA256},
            'cpu_seconds':time.process_time()-started,'novelty_verified':False,'global_optimality_claimed':False}


def compare_radii(source_radius,start_radius,final_radius):
    source,start,final=map(exact,(source_radius,start_radius,final_radius));baseline=min(source,start)
    require(min(source,start,final)>0,'Comparison radii must be positive')
    genuine=final<baseline
    return {'source_radius_exact':str(source),'converted_start_radius_exact':str(start),'final_radius_exact':str(final),
            'conversion_overhead_exact':str(start-source),'gain_vs_source_exact':str(source-final),
            'gain_vs_converted_start_exact':str(start-final),'gain_vs_best_start_exact':str(baseline-final),
            'relative_gain_vs_best_start_exact':str((baseline-final)/baseline),
            'beats_source':final<source,'beats_converted_start':final<start,'genuine_local_gain':genuine,
            'recovery_only':final<start and final>=source,
            'status':'strict_gain_beyond_both_starts' if genuine else 'conversion_recovery_only' if final<start and final>=source else 'no_strict_gain_beyond_best_start'}


def verify_case(instance,candidate_witness,source_witness,source_certificate,
                converted_start_witness,converted_start_certificate,*,source_instance=None,
                converted_start_integer_certificate=None,integer_checker_path=DEFAULT_INTEGER,
                primary_checker_path=None,expected_actual_start_sha256=None):
    """Reuse trusted source/start certificates, dual-check final, compare exactly.

    converted_start_certificate may be the full certify_start result or its
    primary certificate with converted_start_integer_certificate supplied.
    source_instance defaults to instance, and may differ only in nongeometric
    metadata; its exact digest must bind the trusted source certificate.
    """
    started=time.process_time();source_instance=source_instance or instance
    require(canonical_problem(source_instance)==canonical_problem(instance),'Source/current canonical geometries differ')
    source_primary=source_certificate.get('primary',source_certificate)
    source=bind_primary(source_witness,source_primary,source_instance)
    if 'primary' in converted_start_certificate:
        require(converted_start_certificate.get('valid') is True,'Converted start package invalid')
        start_primary=converted_start_certificate['primary'];start_integer=converted_start_certificate.get('independent_integer')
    else:start_primary=converted_start_certificate;start_integer=converted_start_integer_certificate
    require(isinstance(start_integer,dict),'Converted start needs its once-established independent integer proof')
    start=bind_primary(converted_start_witness,start_primary,instance);bind_integer(converted_start_witness,start_integer,instance)
    if expected_actual_start_sha256 is not None:require(expected_actual_start_sha256==start['witness_sha256'],'Actual worker start differs from the certified converted start')
    final=certify_start(instance,candidate_witness,integer_checker_path=integer_checker_path,primary_checker_path=primary_checker_path)
    comparison=compare_radii(source['radius_exact'],start['radius_exact'],final['primary']['objective']) if final['valid'] else None
    return {'version':VERSION,'valid':final['valid'],'primary':final['primary'],'independent_integer':final['independent_integer'],
            'candidate_witness_sha256':canonical_sha(candidate_witness),'source_witness_sha256':source['witness_sha256'],
            'converted_start_witness_sha256':start['witness_sha256'],'instance_sha256':canonical_sha(instance),
            'source_instance_sha256':canonical_sha(source_instance),'source_and_start_geometry_recomputed':False,
            'actual_start_hash_supplied':expected_actual_start_sha256 is not None,'comparison':comparison,
            'algorithm_scoring_eligible':bool(final['valid'] and expected_actual_start_sha256 is not None),
            'verified_algorithm_gain':bool(comparison and comparison['genuine_local_gain'] and expected_actual_start_sha256 is not None),
            'checker_sha256':final['checker_sha256'],'cpu_seconds':time.process_time()-started,
            'novelty_verified':False,'global_optimality_claimed':False}


def read_reference(reference,base):
    """File-byte SHA and parsed canonical SHA have distinct, explicit fields."""
    require(isinstance(reference,dict) and 'path' in reference and 'file_sha256' in reference,'Input references require path and file_sha256')
    path=Path(reference['path']);path=path if path.is_absolute() else Path(base)/path
    raw=path.read_bytes();require(hashlib.sha256(raw).hexdigest()==reference['file_sha256'],'Input file-byte SHA256 mismatch')
    value=json.loads(raw)
    if 'canonical_sha256' in reference:require(canonical_sha(value)==reference['canonical_sha256'],'Parsed input canonical SHA256 mismatch')
    return value


def verify_request(request_path):
    """Run a hash-bound request inside an already reserved worker process."""
    request_path=Path(request_path).resolve();request=json.loads(request_path.read_text());base=request_path.parent
    common={k:read_reference(request[k],base) for k in ('instance',)}
    kwargs={key:str((base/request[key]).resolve()) for key in ('integer_checker_path','primary_checker_path') if request.get(key)}
    if request.get('mode')=='certify_start':
        result=certify_start(common['instance'],read_reference(request['witness'],base),**kwargs)
    elif request.get('mode')=='verify_case':
        common.update({k:read_reference(request[k],base) for k in ('candidate_witness','source_witness','source_certificate','converted_start_witness','converted_start_certificate')})
        if 'source_instance' in request:common['source_instance']=read_reference(request['source_instance'],base)
        result=verify_case(**common,expected_actual_start_sha256=request.get('expected_actual_start_sha256'),**kwargs)
    else:raise ValueError('Unknown verification mode')
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('request');parser.add_argument('--output',required=True);args=parser.parse_args()
    result=verify_request(args.request)
    output=Path(args.output);output.parent.mkdir(parents=True,exist_ok=True)
    temporary=output.with_suffix(output.suffix+f'.{os.getpid()}.tmp');temporary.write_text(json.dumps(result,indent=2)+'\n');os.replace(temporary,output)
    print(json.dumps({'valid':result['valid'],'output':str(output),'cpu_seconds':result['cpu_seconds']}))
    raise SystemExit(0 if result['valid'] else 1)


if __name__=='__main__':main()
