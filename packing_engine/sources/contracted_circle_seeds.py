"""Convert already certified strongest circle witnesses to safe numeric starts."""
import hashlib,json,time
from pathlib import Path
from fractions import Fraction

def main():
    start=time.process_time()
    import numpy as np
    from ..search import _feasible,_witness
    root=Path('catalog/extra_seeds/contracted_circles');root.mkdir(parents=True,exist_ok=True)
    sha=lambda path:hashlib.sha256(Path(path).read_bytes()).hexdigest()
    def write(path,data):path.write_text(json.dumps(data,indent=2)+'\n')
    entries=[]
    for n in [488,639,926]:
        name=f'cci-{n}';folder=Path('results/certified')/(name+'-exact-contraction');source=folder/'witness.json';certificate=folder/'certificate.json'
        raw=source.read_bytes();w=json.loads(raw);assert w['n']==n and len(w['objects'])==n
        assert all(Fraction(o['r'])==1 for o in w['objects'])
        assert json.loads(certificate.read_text())['valid']
        snapshot=root/(name+'-exact-source-witness.json')
        if snapshot.exists():assert snapshot.read_bytes()==raw,'Refuse overwrite changed immutable witness'
        else:snapshot.write_bytes(raw)
        points=np.array([[float(Fraction(o['x'])),float(Fraction(o['y']))] for o in w['objects']]);radii=np.ones(n)
        best,size=_feasible(points,radii,'circles_in_circle');witness=_witness(best,radii,size,'circles_in_circle',['1']*n)
        previous=Path('results/checkpoints')/(name+'.json');old=json.loads(previous.read_text())
        state={'instance_id':name,'seed':-1,'iteration':0,'objective':size,'best_size':size,'best_points':best.tolist(),'witness':witness,
               'operators':{},'history':[],'total_search_cpu_seconds':0.,'prior_certified_objective_exact':w['container']['radius'],
               'source_witness_sha256':sha(source),'origin':'safe floating-point conversion of already certified exact contraction; not a new search gain'}
        path=root/(name+'-seed-state.json')
        if path.exists():assert json.loads(path.read_text())==state,'Refuse overwrite changed immutable numeric start'
        else:write(path,state)
        entries.append({'instance_id':name,'source_witness_path':str(snapshot),'source_witness_sha256':sha(snapshot),
                        'source_certificate_path':str(certificate),'source_certificate_sha256':sha(certificate),
                        'seed_state_path':str(path),'seed_state_sha256':sha(path),'prior_certified_objective_exact':w['container']['radius'],
                        'numerical_start_objective_exact':witness['container']['radius'],
                        'conversion_radius_excess_exact':str(Fraction(witness['container']['radius'])-Fraction(w['container']['radius'])),
                        'previous_checkpoint_objective':old['objective'],'previous_checkpoint_sha256':sha(previous),
                        'origin':state['origin'],'certification_status':'Source exactly certified; repaired numerical conversion pending fresh independent check'})
    manifest={'entries':entries,'frozen_catalog_sha256':sha('catalog/frozen_instances.jsonl'),'preparation_cpu_seconds':time.process_time()-start}
    write(root/'manifest.json',manifest)
    print(json.dumps(manifest,indent=2))
if __name__=='__main__':main()
