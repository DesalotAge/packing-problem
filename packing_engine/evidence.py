"""Adopt audited supplemental evidence without rewriting frozen experiment inputs."""
import copy
import hashlib
import json
from fractions import Fraction
from pathlib import Path


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def supplement(root, instances):
    root=Path(root)
    frozen_file=root/'catalog/frozen_instances.jsonl'
    if not frozen_file.exists():frozen_file=root/'catalog/instances.jsonl'
    frozen_hash=sha256(frozen_file)
    items={i['id']:copy.deepcopy(i) for i in instances}
    changes=[]
    override_file=root/'catalog/exact_bound_overrides.json'
    if override_file.exists():
        data=json.loads(override_file.read_text())
        if data['frozen_catalog_sha256']!=frozen_hash:raise ValueError('Supplement refers to a different frozen catalogue')
        for override in data['overrides']:
            ident=override['id']
            if ident not in items:continue
            instance=items[ident];old=instance['benchmark']['interval'];new=override['benchmark_interval']
            if override['source_url']!=instance['benchmark']['source_url']:raise ValueError('Override source mismatch')
            if sha256(root/override['source_snapshot'])!=override['source_sha256']:raise ValueError('Source snapshot checksum mismatch')
            if not Fraction(old['lower'])<=Fraction(new['lower'])<=Fraction(new['upper'])<=Fraction(old['upper']):
                raise ValueError('Refinement is not contained within original comparison interval')
            instance['benchmark'].setdefault('original_interval',old)
            instance['benchmark']['interval']={**new,'policy':'audited exact-expression refinement'}
            instance['benchmark']['exact_expression']=override['exact_expression']
            instance['benchmark']['refinement_evidence']=override
            instance.setdefault('supplemental_evidence',[]).append({'path':str(override_file.relative_to(root)),'sha256':sha256(override_file)})
            changes.append({'id':ident,'change':'narrower exact-expression interval'})
    for filename in ('pending_public_competitors.json','pending_additional_competitors.json'):
        competitor_file=root/'catalog'/filename
        if not competitor_file.exists():continue
        data=json.loads(competitor_file.read_text())
        if data['frozen_catalog_sha256']!=frozen_hash:raise ValueError('Competing bounds refer to a different frozen catalogue')
        for entry in data['instances']:
            ident=entry['id'];reports=entry['stronger_public_reports']
            if ident not in items or not reports:continue
            instance=items[ident];benchmark=instance['benchmark'];old=benchmark['interval']
            if instance['objective'] not in ('minimize','maximize'):raise ValueError('Unknown objective direction')
            combine=min if instance['objective']=='minimize' else max
            low=combine([Fraction(old['lower'])]+[Fraction(r['lower']) for r in reports])
            high=combine([Fraction(old['upper'])]+[Fraction(r['upper']) for r in reports])
            if low>high:raise ValueError('Invalid competing benchmark interval')
            benchmark.setdefault('original_interval',old)
            benchmark.setdefault('original_source_url',benchmark['source_url'])
            benchmark.setdefault('original_value',benchmark.get('value'))
            benchmark['interval']={'lower':str(low),'upper':str(high),'policy':'Best conservative bound across initial sources and subsequently audited public reports'}
            benchmark['value']=str((low+high)/2)
            best=combine(reports,key=lambda r:Fraction(r['upper' if instance['objective']=='minimize' else 'lower']))
            benchmark['source_url']=best['source']
            benchmark['competing_public_reports']=reports
            instance.setdefault('supplemental_evidence',[]).append({'path':str(competitor_file.relative_to(root)),'sha256':sha256(competitor_file)})
            changes.append({'id':ident,'change':'stronger previously public competing bound','source':best['source']})
    seed_manifest=root/'catalog/extra_seeds/manifest.json'
    if seed_manifest.exists():
        data=json.loads(seed_manifest.read_text())
        if data['frozen_catalog_sha256']!=frozen_hash:raise ValueError('Seed supplement refers to different catalogue')
        for entry in data['seeds']:
            ident=entry['instance_id']
            if ident not in items:continue
            if sha256(root/entry['coordinates_path'])!=entry['seed_sha256']:raise ValueError('Seed checksum mismatch')
            if sha256(root/entry['source_snapshot'])!=entry['source_sha256']:raise ValueError('Seed source checksum mismatch')
            instance=items[ident]
            if instance.get('coordinates_path'):continue
            instance['coordinates_path']=entry['coordinates_path']
            instance['coordinates_status']='supplemental public numerical seed; not certified'
            instance['coordinates_seed_objective']=entry['nominal_container_radius']
            instance.setdefault('supplemental_evidence',[]).append(entry)
            changes.append({'id':ident,'change':'additional source coordinates','nominal_objective':entry['nominal_container_radius']})
    vidit_manifest=root/'catalog/extra_seeds/vidit-manifest.json'
    if vidit_manifest.exists():
        data=json.loads(vidit_manifest.read_text())
        for entry in data['entries']:
            ident=entry['id']
            if ident not in items:continue
            for path_key,hash_key in [('raw_path','raw_sha256'),('coordinates_path','coordinates_sha256')]:
                if sha256(root/entry[path_key])!=entry[hash_key]:raise ValueError('Public seed checksum mismatch')
            seed=json.loads((root/entry['coordinates_path']).read_text())
            if seed['n']!=items[ident]['n'] or len(seed['objects'])!=items[ident]['n']:raise ValueError('Public seed count mismatch')
            instance=items[ident]
            instance['coordinates_path']=entry['coordinates_path']
            instance['coordinates_status']='public pending configuration; independent verification still required'
            instance['coordinates_seed_objective']=seed['container']['radius']
            instance.setdefault('supplemental_evidence',[]).append(entry)
            changes.append({'id':ident,'change':'stronger public source coordinates','source_n':entry['source_n']})
    for filename in ('manifest.json','batch_candidates.json'):
        diagram_manifest=root/'catalog/diagram_seeds'/filename
        if not diagram_manifest.exists():continue
        data=json.loads(diagram_manifest.read_text())
        for entry in data['entries']:
            ident=entry['instance_id']
            if ident not in items:continue
            state_key='best_refined_state' if entry.get('best_refined_state_path') else 'digitized_state'
            for key in ('source_image',state_key):
                if sha256(root/entry[key+'_path'])!=entry[key+'_sha256']:raise ValueError('Diagram evidence checksum mismatch')
            state=json.loads((root/entry[state_key+'_path']).read_text())
            if state.get('instance_id')!=ident or len(state.get('best_poses',[]))!=items[ident]['n']:
                raise ValueError('Diagram seed does not match instance count or identity')
            instance=items[ident]
            quality=float(state['best_size'])
            prior_quality=instance.get('seed_state_objective')
            coordinate_quality=instance.get('coordinates_seed_objective')
            if prior_quality is not None and float(prior_quality)<=quality:continue
            if coordinate_quality is not None and float(Fraction(coordinate_quality))<=quality:continue
            instance.update(seed_state_path=entry[state_key+'_path'],seed_state_sha256=entry[state_key+'_sha256'],
                seed_state_objective=state['best_size'],seed_state_origin='image-derived numerical estimates')
            instance.setdefault('supplemental_evidence',[]).append(entry)
            changes.append({'id':ident,'change':'digitized source-topology seed; not published coordinate data',
                            'nominal_objective':state['best_size']})
    contraction_manifest=root/'catalog/extra_seeds/contracted_circles/manifest.json'
    if contraction_manifest.exists():
        data=json.loads(contraction_manifest.read_text())
        if data['frozen_catalog_sha256']!=frozen_hash:raise ValueError('Certified-start supplement refers to a different frozen catalogue')
        for entry in data['entries']:
            ident=entry['instance_id']
            if ident not in items:continue
            for prefix in ('source_witness','source_certificate','seed_state'):
                if sha256(root/entry[prefix+'_path'])!=entry[prefix+'_sha256']:
                    raise ValueError('Certified-start checksum mismatch')
            witness=json.loads((root/entry['source_witness_path']).read_text())
            certificate=json.loads((root/entry['source_certificate_path']).read_text())
            digest=hashlib.sha256(json.dumps(witness,sort_keys=True,separators=(',',':')).encode()).hexdigest()
            instance=items[ident]
            if not (certificate.get('valid') and certificate.get('canonical_binding_valid') and
                    certificate.get('witness_sha256')==digest and
                    instance['family']==witness['family']=='circles_in_circle' and
                    instance['n']==witness['n']==len(witness['objects']) and
                    Fraction(certificate['objective'])==Fraction(witness['container']['radius'])==Fraction(entry['prior_certified_objective_exact']) and
                    all(Fraction(obj['r'])==1 for obj in witness['objects'])):
                raise ValueError('Certified-start canonical identity mismatch')
            state=json.loads((root/entry['seed_state_path']).read_text())
            if state['instance_id']!=ident or len(state['best_points'])!=instance['n']:
                raise ValueError('Converted seed-state identity mismatch')
            quality=float(state['best_size'])
            if instance.get('seed_state_objective') is not None and float(instance['seed_state_objective'])<=quality:continue
            instance.update(seed_state_path=entry['seed_state_path'],seed_state_sha256=entry['seed_state_sha256'],
                seed_state_objective=quality,seed_state_origin=entry['origin'],
                prior_certified_objective_exact=entry['prior_certified_objective_exact'])
            instance.setdefault('supplemental_evidence',[]).append(entry)
            changes.append({'id':ident,'change':'numerical start from an already certified packing; prior gain is not new search progress',
                            'nominal_objective':quality})
    return list(items.values()),changes


def prepare_seed_checkpoint(root,instance,round_number):
    """Retain the old checkpoint, but let a better newly available seed initialize.

    The old best survives in all_attempts and the archived checkpoint. The new
    seed is still repaired numerically and independently checked after search.
    """
    root=Path(root)
    path=root/'results/checkpoints'/f"{instance['id']}.json"
    if instance.get('seed_state_path'):
        source=root/instance['seed_state_path']
        if sha256(source)!=instance['seed_state_sha256']:raise ValueError('Seed-state checksum mismatch')
        new=json.loads(source.read_text())
        new.setdefault('objective',new['best_size'])
        previous=json.loads(path.read_text()) if path.exists() else None
        if previous is None or float(new['best_size'])<float(previous['objective']):
            archive=None
            if previous:
                archive=path.with_name(path.stem+f'.before-seed-round-{round_number}.json')
                if archive.exists():return None
                path.replace(archive)
            from .scheduler import atomic_json
            atomic_json(path,new)
            return {'instance_id':instance['id'],'previous_checkpoint':str(archive.relative_to(root)) if archive else None,
                    'new_seed_state':instance['seed_state_path'],'new_seed_nominal_objective':new['best_size'],
                    'origin':instance.get('seed_state_origin','numerical seed estimates; independently check later results')}
    seeds=[e for e in instance.get('supplemental_evidence',[]) if 'nominal_container_radius' in e]
    quality=instance.get('coordinates_seed_objective',seeds[-1]['nominal_container_radius'] if seeds else None)
    if quality is None or not path.exists():return None
    state=json.loads(path.read_text())
    if float(Fraction(quality))>=float(state['objective']):return None
    archive=path.with_name(path.stem+f'.before-supplement-round-{round_number}.json')
    if archive.exists():return None
    path.replace(archive)
    return {'instance_id':instance['id'],'previous_checkpoint':str(archive.relative_to(root)),
            'previous_objective':state['objective'],'new_seed_nominal_objective':quality}
