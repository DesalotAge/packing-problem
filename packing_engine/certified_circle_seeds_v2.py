"""Identity-bound, append-only storage for stronger certified circle starts.

Planning is read-only. Applying needs an explicit plan and manifest compare-and-
swap. No search, checkpoint mutation, geometric proof, or queue insertion occurs.
Fresh conversion witnesses are exported as requests for the existing cert queue.
"""
from __future__ import annotations
import argparse,fcntl,hashlib,json,os,re,tempfile,time
from fractions import Fraction
from pathlib import Path

VERSION='certified-circle-seeds-v2'
SEARCH_SHA256='07ae6b44f2aab5c6047e1d95643a0bc48fee8b56963db1deea3b61b60b2b1fbc'
GEOMETRY_SHA256='692cc2a661dbd92319f5fa8b202599d33e1ecb011b89245955e46fafe96fd324'
ORIGIN='safe floating-point conversion of strongest certified packing; all prior search and analytic gains predate this seed preparation'


def require(value,message):
    if not value:raise ValueError(message)
def sha(raw):return hashlib.sha256(raw).hexdigest()
def canonical(value):return sha(json.dumps(value,sort_keys=True,separators=(',',':')).encode())
def encoded(value):return (json.dumps(value,sort_keys=True,indent=2)+'\n').encode()
def read(path):return json.loads(Path(path).read_bytes())
def file_sha(path):return sha(Path(path).read_bytes())
def resolve(root,path):
    path=Path(path)
    return (path if path.is_absolute() else root/path).resolve()

def signature(instance):
    require(instance.get('family')=='circles_in_circle','Only equal circles in circles are supported')
    n=instance.get('n');require(type(n) is int and n>0,'Invalid canonical count')
    require(instance.get('id')==f'cci-{n}','Instance ID/count mismatch')
    require(instance.get('objective')=='minimize' and instance.get('objective_quantity')=='container_radius','Wrong objective definition')
    require(instance.get('radii_mode','equal')=='equal','Wrong radii mode')
    if 'radii' in instance:require(len(instance['radii'])==n and all(Fraction(r)==1 for r in instance['radii']),'Non-unit canonical radii')
    return {k:instance.get(k) for k in ('id','n','family','objective','objective_quantity','definition','normalization')}


def validate_bundle(root,folder,catalog,records):
    folder=resolve(root,folder);names=['witness.json','certificate.json','instance.json','assessment.json']
    raw={name:(folder/name).read_bytes() for name in names};data={name:json.loads(v) for name,v in raw.items()}
    w,c,i,a=[data[name] for name in names];name=i['id'];sig=signature(i)
    require(name in catalog and sig==signature(catalog[name]),'Dossier differs from trusted canonical catalogue')
    n=i['n'];digest=canonical(w);radius=Fraction(w['container']['radius'])
    require(radius>0 and w['family']=='circles_in_circle' and type(w['n']) is int and w['n']==n==len(w['objects']),'Witness family/count/objective mismatch')
    require(Fraction(w.get('object_radius','1'))==1 and all(Fraction(o['r'])==1 for o in w['objects']),'Non-unit witness radii')
    for obj in w['objects']:Fraction(obj['x']);Fraction(obj['y'])
    require(c.get('valid') is True and c.get('canonical_binding_valid') is True and not c.get('errors'),'Source certificate failed')
    require(c.get('instance_id')==name and c.get('instance_sha256')==canonical(i),'Certificate instance identity mismatch')
    require(c.get('witness_sha256')==digest and Fraction(c['objective'])==radius,'Certificate witness/objective identity mismatch')
    require(c.get('n')==n and c.get('family')=='circles_in_circle' and c.get('objective_name')=='container_radius','Certificate geometry/quantity mismatch')
    require(a.get('category')=='A' and a.get('valid') is True and a.get('canonical_binding_valid') is True and a.get('novelty_verified') is True,'Source is not an independently accepted A dossier')
    require(a.get('instance_id')==name and a.get('witness_sha256')==digest and Fraction(a['certified_objective'])==radius,'Assessment identity mismatch')
    require(name in records,'Dossier missing from current record index');record=records[name]
    require(resolve(root,record['folder']).resolve()==folder.resolve(),'Dossier is not the current indexed best folder')
    require(record['witness_sha256']==digest and Fraction(record['objective_exact'])==radius and record['n']==n and record['family']=='circles_in_circle' and record['objective_sense']=='minimize','Record index binding mismatch')
    audit_path=resolve(root,a['source_audit_path'])
    if not audit_path.is_file():audit_path=folder/a['source_audit_path']
    audit_raw=audit_path.read_bytes();audit=json.loads(audit_raw)
    require(sha(audit_raw)==a['source_audit_sha256'],'Source audit hash mismatch')
    require(audit.get('n')==n and Fraction(audit['candidate_radius'])==radius and audit.get('candidate_witness_sha256')==digest and audit.get('novelty_audit_supports_improvement') is True,'Source audit candidate binding mismatch')
    require(Fraction(audit['strict_strongest_gap_lower'])>0,'No positive audited comparison margin')
    raw['novelty_audit.json']=audit_raw
    return {'instance_id':name,'folder':str(folder),'objective_exact':str(radius),'canonical_witness_sha256':digest,
            'source_files':{key:sha(value) for key,value in raw.items()}},raw,data


def preserve(root,raw,label,*,project_root=None):
    digest=sha(raw);path=root/(label+'-'+digest+'.json')
    try:
        with path.open('xb') as stream:stream.write(raw);stream.flush();os.fsync(stream.fileno())
    except FileExistsError:require(path.read_bytes()==raw,'Content-addressed file collision or tampering')
    durable=path.resolve().relative_to(Path(project_root).resolve()) if project_root is not None else path
    return str(durable),digest


def immutable_files(root,manifest):
    found=dict(manifest.get('immutable_pilot_seed_hashes',{}))
    for e in manifest['entries']:
        for path_key,hash_key in [('seed_state_path','seed_state_sha256'),('source_witness_path','source_witness_sha256'),
              ('source_certificate_path','source_certificate_sha256'),('canonical_instance_path','canonical_instance_file_sha256'),
              ('source_assessment_path','source_assessment_sha256'),('source_audit_path','source_audit_sha256')]:
            if path_key in e:found[e[path_key]]=e[hash_key]
    for path,digest in found.items():require(file_sha(resolve(root,path))==digest,'Existing immutable input was changed: '+path)
    return found


def plan_refresh(folders,*,root='.',manifest_path='catalog/extra_seeds/contracted_circles/manifest.json',
                 catalog_path='catalog/frozen_instances.jsonl',index_path='reports/verified_records.json'):
    root=Path(root).resolve();manifest_file=resolve(root,manifest_path);m=read(manifest_file)
    existing={e['instance_id']:e for e in m['entries']};require(len(existing)==len(m['entries']),'Duplicate existing entries')
    immutable_files(root,m)
    catalog={i['id']:i for i in map(json.loads,resolve(root,catalog_path).read_text().splitlines())}
    records={i['instance_id']:i for i in read(resolve(root,index_path))['records']};sources=[];seen=set()
    for folder in folders:
        source,_,_=validate_bundle(root,folder,catalog,records);name=source['instance_id']
        require(name not in seen,'Duplicate source instance');seen.add(name)
        previous=existing.get(name);value=Fraction(source['objective_exact'])
        source['action']='append' if previous is None else ('replace' if value<Fraction(previous['prior_certified_objective_exact']) else 'keep')
        source['previous_objective_exact']=previous.get('prior_certified_objective_exact') if previous else None;sources.append(source)
    return {'version':VERSION,'root':str(root),'manifest_path':str(manifest_file),'manifest_sha256':file_sha(manifest_file),
            'catalog_path':str(resolve(root,catalog_path)),'catalog_sha256':file_sha(resolve(root,catalog_path)),
            'index_path':str(resolve(root,index_path)),'index_sha256':file_sha(resolve(root,index_path)),
            'sources':sources,'changed':[s['instance_id'] for s in sources if s['action']!='keep'],
            'conversion_rule':'Frozen _feasible and _witness only; no optimization; prior gains not new search gains.'}


def convert_source(witness,root):
    require(file_sha(root/'packing_engine/search.py')==SEARCH_SHA256,'Frozen search hash differs')
    require(file_sha(root/'packing_engine/geometry.py')==GEOMETRY_SHA256,'Frozen geometry hash differs')
    for name in ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','NUMEXPR_NUM_THREADS'):os.environ[name]='1'
    import numpy as np
    from .search import _feasible,_witness
    points=np.array([[float(Fraction(o['x'])),float(Fraction(o['y']))] for o in witness['objects']]);radii=np.ones(len(points))
    require(np.isfinite(points).all(),'Unrepresentable source coordinates')
    repaired=_feasible(points,radii,'circles_in_circle');require(repaired is not None,'Frozen repair failed')
    best,size=repaired;require(np.isfinite(best).all() and np.isfinite(size),'Nonfinite numerical conversion')
    return best.tolist(),float(size),_witness(best,radii,size,'circles_in_circle',['1']*len(best))


def atomic_replace(path,raw):
    fd,name=tempfile.mkstemp(prefix=path.name+'.',suffix='.tmp',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as stream:stream.write(raw);stream.flush();os.fsync(stream.fileno())
        os.replace(name,path)
    finally:
        if os.path.exists(name):os.unlink(name)


def apply_plan(plan):
    started=time.process_time();require(plan['version']==VERSION,'Unknown plan version');root=Path(plan['root']);manifest=Path(plan['manifest_path'])
    with (manifest.parent/'.certified-refresh-v2.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        current=plan_refresh([s['folder'] for s in plan['sources']],root=root,manifest_path=manifest,catalog_path=plan['catalog_path'],index_path=plan['index_path'])
        # Repeating a committed plan is a no-op only if ALL source identities still
        # match and no requested source is stronger than the current manifest.
        for a,b in zip(plan['sources'],current['sources']):
            require(a['source_files']==b['source_files'] and a['instance_id']==b['instance_id'],'Source dossier changed since review')
        require(current['catalog_sha256']==plan['catalog_sha256'],'Canonical catalogue changed since review')
        if not current['changed']:
            return {'version':VERSION,'status':'no_change','changed':[],'manifest_sha256':current['manifest_sha256'],'process_cpu_seconds':time.process_time()-started}
        require(current['manifest_sha256']==plan['manifest_sha256'],'Manifest changed since review; make a fresh plan')
        raw_manifest=manifest.read_bytes();m=json.loads(raw_manifest);old={e['instance_id']:e for e in m['entries']};entries=dict(old)
        preserved=immutable_files(root,m);storage=manifest.parent;requests=[]
        store=lambda raw,label:preserve(storage,raw,label,project_root=root)
        catalog={i['id']:i for i in map(json.loads,Path(plan['catalog_path']).read_text().splitlines())};records={i['instance_id']:i for i in read(plan['index_path'])['records']}
        # Complete all numerical conversions before writing any new seed files.
        prepared=[]
        for source in current['sources']:
            if source['action']=='keep':continue
            checked,raw,data=validate_bundle(root,source['folder'],catalog,records)
            require(checked['source_files']==source['source_files'],'Source changed during apply')
            w=data['witness.json'];points,size,nw=convert_source(w,root)
            require(nw['family']=='circles_in_circle' and nw['n']==w['n'] and len(points)==w['n'],'Converter count/family mismatch')
            prepared.append((source,raw,data,points,size,nw))
        for source,raw,data,points,size,nw in prepared:
            name=source['instance_id'];paths={key:store(value,name+'-source-'+key.removesuffix('.json')) for key,value in raw.items()}
            wp,wh=paths['witness.json'];cp,ch=paths['certificate.json'];ip,ih=paths['instance.json'];ap,ah=paths['assessment.json'];up,uh=paths['novelty_audit.json']
            exact=source['objective_exact'];state={'instance_id':name,'seed':-1,'iteration':0,'objective':size,'best_size':size,'best_points':points,'witness':nw,
                 'operators':{},'history':[],'total_search_cpu_seconds':0.,'prior_certified_objective_exact':exact,
                 'round_start_objective':size,'objective_gain':0.,'source_witness_sha256':wh,'origin':ORIGIN,'conversion_method':VERSION}
            sp,sh=store(encoded(state),name+'-seed-state');np,nh=store(encoded(nw),name+'-conversion-witness')
            entry={'instance_id':name,'source_witness_path':wp,'source_witness_sha256':wh,'source_certificate_path':cp,'source_certificate_sha256':ch,
                   'canonical_instance_path':ip,'canonical_instance_file_sha256':ih,'canonical_instance_sha256':canonical(data['instance.json']),
                   'canonical_source_witness_sha256':canonical(data['witness.json']),'source_canonical_binding_valid':True,
                   'source_assessment_path':ap,'source_assessment_sha256':ah,'source_audit_path':up,'source_audit_sha256':uh,
                   'seed_state_path':sp,'seed_state_sha256':sh,'conversion_witness_path':np,'conversion_witness_sha256':nh,
                   'prior_certified_objective_exact':exact,'numerical_start_objective_exact':nw['container']['radius'],
                   'conversion_radius_excess_exact':str(Fraction(nw['container']['radius'])-Fraction(exact)),
                   'origin':ORIGIN,'conversion_method':VERSION,'certification_status':'Source certified; numerical conversion pending fresh independent exact certification',
                   'source_dossier_path':str(Path(source['folder']).relative_to(root))}
            if name in old:entry.update(superseded_seed_state_path=old[name]['seed_state_path'],superseded_seed_state_sha256=old[name]['seed_state_sha256'])
            checkpoint=root/'results/checkpoints'/(name+'.json')
            if checkpoint.is_file():
                snapshot=checkpoint.read_bytes();entry.update(previous_checkpoint_objective=json.loads(snapshot)['objective'],previous_checkpoint_sha256=sha(snapshot))
            entries[name]=entry
            requests.append({'instance_id':name,'kind':'certify','suggested_allocation_cpu_seconds':15,
                 'witness_path':np,'witness_file_sha256':nh,'canonical_instance':data['instance.json'],
                 'canonical_witness_sha256':canonical(nw),'source_exact_objective':exact,
                 'numerical_objective_exact':nw['container']['radius'],'seed_state_path':sp,'seed_state_sha256':sh})
        for path,digest in preserved.items():require(file_sha(resolve(root,path))==digest,'Immutable input changed during conversion')
        for name,e in old.items():
            if name not in current['changed']:require(entries[name]==e,'Unselected entry changed')
        archive,archive_sha=store(raw_manifest,'manifest-history')
        history={'previous_manifest_path':archive,'previous_manifest_sha256':archive_sha,'changed':current['changed'],
                 'source_files':{s['instance_id']:s['source_files'] for s in current['sources']},'version':VERSION}
        m['entries']=[entries[e['instance_id']] for e in m['entries']]+[entries[name] for name in sorted(set(entries)-set(old))]
        m.setdefault('manifest_history',[]).append(history);m['conversion_rule']=current['conversion_rule'];m['latest_certified_seed_refresh_v2']=history
        new_raw=encoded(m);snapshot,snapshot_sha=store(new_raw,'manifest-snapshot')
        request_path,request_sha=store(encoded({'version':VERSION,'requests':requests,'manifest_sha256':snapshot_sha}),'certification-requests')
        atomic_replace(manifest,new_raw)
        return {'version':VERSION,'status':'updated','changed':current['changed'],'manifest_sha256':snapshot_sha,'manifest_snapshot_path':snapshot,
                'previous_manifest_path':archive,'previous_manifest_sha256':archive_sha,'original_inputs_preserved':True,
                'certification_requests_path':request_path,'certification_requests_sha256':request_sha,
                'process_cpu_seconds':time.process_time()-started,'live_checkpoints_modified':False}


def main():
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest='command',required=True)
    q=sub.add_parser('plan');q.add_argument('folders',nargs='+');q.add_argument('--output',required=True)
    q=sub.add_parser('apply');q.add_argument('plan');q.add_argument('--receipt',required=True)
    args=p.parse_args()
    target=Path(args.output if args.command=='plan' else args.receipt)
    require(not target.exists(),'Output already exists; use a fresh receipt/plan path')
    if args.command=='plan':value=plan_refresh(args.folders)
    else:value=apply_plan(read(args.plan))
    with target.open('xb') as stream:stream.write(encoded(value))
    print(json.dumps(value))
if __name__=='__main__':main()
