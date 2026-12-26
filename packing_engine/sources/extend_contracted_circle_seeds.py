"""Append content-addressed certified-circle seed conversions, retaining pilot bytes."""
import hashlib,json,time
from fractions import Fraction
from pathlib import Path

def main():
    started=time.process_time()
    import numpy as np
    from ..search import _feasible,_witness,atomic_json
    root=Path('catalog/extra_seeds/contracted_circles');manifest_path=root/'manifest.json';m=json.loads(manifest_path.read_text())
    sha=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest()
    canonical_hash=lambda d:hashlib.sha256(json.dumps(d,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    originals={e['seed_state_path']:e['seed_state_sha256'] for e in m['entries']}
    entries={e['instance_id']:e for e in m['entries']}
    def preserve(raw,label):
        digest=hashlib.sha256(raw).hexdigest();path=root/(label+'-'+digest[:20]+'.json')
        if path.exists():assert path.read_bytes()==raw
        else:path.write_bytes(raw)
        return str(path),digest
    for folder in sorted(Path('results/certified').glob('cci-*-exact-contraction')):
        assessment=json.loads((folder/'assessment.json').read_text())
        if assessment.get('category')!='A':continue
        source=folder/'witness.json';w=json.loads(source.read_text());certificate=json.loads((folder/'certificate.json').read_text());instance=json.loads((folder/'instance.json').read_text())
        name=instance['id'];n=instance['n'];assert certificate['valid'] and certificate['canonical_binding_valid']
        assert certificate['witness_sha256']==canonical_hash(w) and certificate['instance_sha256']==canonical_hash(instance)
        assert certificate['instance_id']==name and w['n']==n and len(w['objects'])==n and w['family']=='circles_in_circle'
        assert all(Fraction(o['r'])==1 for o in w['objects']);assert Fraction(certificate['objective'])==Fraction(w['container']['radius'])
        cp,ch=preserve((folder/'certificate.json').read_bytes(),name+'-source-certificate')
        ip,ih=preserve((folder/'instance.json').read_bytes(),name+'-canonical-instance')
        if name not in entries:
            sp,sh=preserve(source.read_bytes(),name+'-source-witness')
            points=np.array([[float(Fraction(o['x'])),float(Fraction(o['y']))] for o in w['objects']]);radii=np.ones(n)
            best,size=_feasible(points,radii,'circles_in_circle');nw=_witness(best,radii,size,'circles_in_circle',['1']*n)
            state={'instance_id':name,'seed':-1,'iteration':0,'objective':size,'best_size':size,'best_points':best.tolist(),'witness':nw,
              'operators':{},'history':[],'total_search_cpu_seconds':0.,'prior_certified_objective_exact':w['container']['radius'],
              'source_witness_sha256':sh,'origin':'safe floating-point conversion of already certified exact contraction; not a new search gain'}
            raw=(json.dumps(state,indent=2)+'\n').encode();path,digest=preserve(raw,name+'-seed-state')
            oldpath=Path('results/checkpoints')/(name+'.json');old=json.loads(oldpath.read_text())
            entries[name]={'instance_id':name,'source_witness_path':sp,'source_witness_sha256':sh,'seed_state_path':path,'seed_state_sha256':digest,
              'prior_certified_objective_exact':w['container']['radius'],'numerical_start_objective_exact':nw['container']['radius'],
              'conversion_radius_excess_exact':str(Fraction(nw['container']['radius'])-Fraction(w['container']['radius'])),
              'previous_checkpoint_objective':old['objective'],'previous_checkpoint_sha256':sha(oldpath),'origin':state['origin'],
              'certification_status':'Exact source certified; safe numeric conversion pending fresh all-pair exact verification'}
        e=entries[name];assert e['source_witness_sha256']==sha(source),'Existing source changed; use separately reviewed new variant'
        e.update(source_certificate_path=cp,source_certificate_sha256=ch,canonical_instance_path=ip,canonical_instance_file_sha256=ih,
                 canonical_instance_sha256=canonical_hash(instance),canonical_source_witness_sha256=canonical_hash(w),source_canonical_binding_valid=True)
    for path,digest in originals.items():assert sha(path)==digest
    m['entries']=sorted(entries.values(),key=lambda e:int(e['instance_id'].split('-')[1]));m['extension_cpu_seconds']=time.process_time()-started
    m['immutable_pilot_seed_hashes']=originals;m['conversion_rule']='Float conversion plus frozen _feasible only; analytic contraction pre-exists this seed preparation.'
    atomic_json(manifest_path,m);print(json.dumps({'entries':len(entries),'extension_cpu_seconds':m['extension_cpu_seconds'],'original_pilot_files_unchanged':True}))
if __name__=='__main__':main()
