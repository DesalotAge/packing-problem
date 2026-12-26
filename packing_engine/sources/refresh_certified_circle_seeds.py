"""Refresh only named stronger certified circle seeds; preserve pilot inputs."""
import hashlib,json,time
from pathlib import Path
from fractions import Fraction

def main(folders):
    started=time.process_time()
    import numpy as np
    from ..search import _feasible,_witness,atomic_json
    root=Path('catalog/extra_seeds/contracted_circles');manifest=root/'manifest.json';raw_manifest=manifest.read_bytes();m=json.loads(raw_manifest)
    old_entries={e['instance_id']:e for e in m['entries']};entries=dict(old_entries);changed=[]
    sha=lambda path:hashlib.sha256(Path(path).read_bytes()).hexdigest()
    canonical=lambda data:hashlib.sha256(json.dumps(data,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    def preserve(raw,label):
        digest=hashlib.sha256(raw).hexdigest();path=root/(label+'-'+digest[:20]+'.json')
        if path.exists():assert path.read_bytes()==raw
        else:path.write_bytes(raw)
        return str(path),digest
    preserved={e['seed_state_path']:e['seed_state_sha256'] for e in m['entries']}
    preserved.update(m.get('immutable_pilot_seed_hashes',{}))
    for folder in map(Path,folders):
        w=json.loads((folder/'witness.json').read_text());cert=json.loads((folder/'certificate.json').read_text());instance=json.loads((folder/'instance.json').read_text());assessment=json.loads((folder/'assessment.json').read_text())
        name=instance['id'];assert name in ['cci-639','cci-926'] and name not in changed
        assert assessment['category']=='A' and cert['valid'] and cert['canonical_binding_valid']
        assert cert['witness_sha256']==canonical(w) and cert['instance_sha256']==canonical(instance) and cert['instance_id']==name
        assert w['family']=='circles_in_circle' and w['n']==instance['n']==len(w['objects'])
        assert all(Fraction(o['r'])==1 for o in w['objects']);R=Fraction(w['container']['radius']);assert R==Fraction(cert['objective'])
        old=old_entries[name];assert R<Fraction(old['prior_certified_objective_exact']),'New source must be strictly stronger'
        sp,sh=preserve((folder/'witness.json').read_bytes(),name+'-source-witness')
        cp,ch=preserve((folder/'certificate.json').read_bytes(),name+'-source-certificate')
        ip,ih=preserve((folder/'instance.json').read_bytes(),name+'-canonical-instance')
        ap,ah=preserve((folder/'assessment.json').read_bytes(),name+'-source-assessment')
        pts=np.array([[float(Fraction(o['x'])),float(Fraction(o['y']))] for o in w['objects']]);radii=np.ones(w['n'])
        best,size=_feasible(pts,radii,'circles_in_circle');nw=_witness(best,radii,size,'circles_in_circle',['1']*w['n'])
        origin='safe floating-point conversion of strongest certified packing; search gain predates this seed preparation'
        state={'instance_id':name,'seed':-1,'iteration':0,'objective':size,'best_size':size,'best_points':best.tolist(),'witness':nw,
               'operators':{},'history':[],'total_search_cpu_seconds':0.,'prior_certified_objective_exact':w['container']['radius'],
               'source_witness_sha256':sh,'origin':origin}
        path,digest=preserve((json.dumps(state,indent=2)+'\n').encode(),name+'-seed-state')
        checkpoint=Path('results/checkpoints')/(name+'.json');previous=json.loads(checkpoint.read_text())
        entries[name]={'instance_id':name,'source_witness_path':sp,'source_witness_sha256':sh,'seed_state_path':path,'seed_state_sha256':digest,
          'source_certificate_path':cp,'source_certificate_sha256':ch,'canonical_instance_path':ip,'canonical_instance_file_sha256':ih,
          'canonical_instance_sha256':canonical(instance),'canonical_source_witness_sha256':canonical(w),'source_canonical_binding_valid':True,
          'source_assessment_path':ap,'source_assessment_sha256':ah,'prior_certified_objective_exact':w['container']['radius'],
          'numerical_start_objective_exact':nw['container']['radius'],'conversion_radius_excess_exact':str(Fraction(nw['container']['radius'])-R),
          'previous_checkpoint_objective':previous['objective'],'previous_checkpoint_sha256':sha(checkpoint),'origin':origin,
          'certification_status':'Source certified and source-audited; floating-point conversion pending fresh independent all-pair exact verification',
          'superseded_seed_state_path':old['seed_state_path'],'superseded_seed_state_sha256':old['seed_state_sha256']}
        changed.append(name)
    assert set(changed)=={'cci-639','cci-926'}
    for name,e in old_entries.items():
        if name not in changed:assert entries[name]==e
    for path,digest in preserved.items():assert sha(path)==digest
    archive,archive_hash=preserve(raw_manifest,'manifest-before-certified-refresh')
    m['entries']=[entries[e['instance_id']] for e in m['entries']]
    m['conversion_rule']='Float conversion plus frozen _feasible only; previously certified source gains are never credited to subsequent search.'
    receipt={'changed':changed,'previous_manifest_path':archive,'previous_manifest_sha256':archive_hash,'source_bundles':list(folders),
             'unchanged_other_entries':len(entries)-len(changed),'original_inputs_preserved':True,'process_cpu_seconds':time.process_time()-started}
    m['latest_certified_seed_refresh']=receipt;atomic_json(manifest,m)
    atomic_json('reports/certified_seed_refresh_639_926.json',receipt)
    print(json.dumps(receipt))
if __name__=='__main__':
    import sys
    main(sys.argv[1:])
