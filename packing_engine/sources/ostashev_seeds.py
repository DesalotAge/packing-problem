"""Read-only conversion of pinned public square coordinates; no optimization."""
import hashlib,json,math,time
from fractions import Fraction
from pathlib import Path
ROOT=Path('catalog/extra_seeds/ostashev')
def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def write(path,value):path.write_text(json.dumps(value,indent=2)+'\n')
def parse(path):
    rows=[s.split() for s in path.read_text().splitlines() if s.strip() and not s.lstrip().startswith('#')]
    assert rows[0][0]=='n' and rows[1][0]=='s'
    n=int(rows[0][1]);size=rows[1][1];objects=rows[2:]
    assert len(objects)==n and all(len(o)==3 for o in objects)
    return n,size,objects

def main():
    start=time.process_time()
    import numpy as np
    from ..search import _polygon_repair,_polygon_witness
    catalog={x['id']:x for x in map(json.loads,Path('catalog/frozen_instances.jsonl').read_text().splitlines())}
    sources=json.loads((ROOT/'sources.json').read_text());records={Path(s['path']).name:s for s in sources['sources']};entries=[]
    for n in [175,204,211,241,264,304]:
        ident=f'squares-{n}';instance=catalog[ident];pk=ROOT/'source'/f'records-n{n:04d}.sqpk';cert=ROOT/'source'/f'records-n{n:04d}.sqcert'
        nn,side,rows=parse(pk);cn,cside,crows=parse(cert);assert nn==cn==n
        exact=[];max_discrepancy=0.
        for row,crow in zip(rows,crows):
            x,y,t=map(Fraction,crow);c=(1-t*t)/(1+t*t);s=2*t/(1+t*t)
            assert c*c+s*s==1
            ax=x-(c-s)/2;ay=y-(s+c)/2
            # Complete exact containment and unit dimension checks. Pair overlaps deliberately not checked here.
            for u,v in [(0,0),(1,0),(1,1),(0,1)]:
                xx=ax+c*u-s*v;yy=ay+s*u+c*v
                assert 0<=xx<=Fraction(cside) and 0<=yy<=Fraction(cside)
            exact.append({'x':str(ax),'y':str(ay),'rotation':{'cos':str(c),'sin':str(s)}})
            angle=math.radians(float(row[2]));max_discrepancy=max(max_discrepancy,abs(math.cos(angle)-float(c)),abs(math.sin(angle)-float(s)),abs(float(row[0])-float(x)),abs(float(row[1])-float(y)))
        assert max_discrepancy<1e-12
        exact_witness={'family':'squares_in_square','shape':'unit_square','n':n,'container':{'side':cside},'objects':exact}
        exact_path=ROOT/f'{ident}-source-rational-witness.json';write(exact_path,exact_witness)
        numerical={'family':'squares_in_square','coordinate_reference':'center','n':n,'container':{'side':side},
                   'objects':[{'x':r[0],'y':r[1],'angle_degrees':r[2],'side':'1'} for r in rows],
                   'origin':'original published decimal source coordinates; no diagram digitization'}
        numeric_path=ROOT/f'{ident}-coordinates.json';write(numeric_path,numerical)
        poses=np.array([[float(r[0])-float(side)/2,float(r[1])-float(side)/2,math.radians(float(r[2]))] for r in rows])
        repaired,L=_polygon_repair(poses,'unit_square','square',4)
        state={'instance_id':ident,'seed':-1,'iteration':0,'objective':L,'best_size':L,'best_poses':repaired.tolist(),
               'witness':_polygon_witness(repaired,'unit_square',L,'square',4,instance),'history':[],'operators':{},'total_search_cpu_seconds':0,
               'status':'converted_public_numerical_seed_pending_independent_verification',
               'origin':'converted original source center-angle coordinates; conservative numerical dilation; not image-derived'}
        state_path=ROOT/f'{ident}-seed-state.json';write(state_path,state)
        original=Fraction(instance['benchmark']['exact_form']) if '/' in str(instance['benchmark'].get('exact_form','')) else None
        checkpoint=Path('results/checkpoints')/(ident+'.json');checkpoint_objective=json.loads(checkpoint.read_text()).get('objective') if checkpoint.exists() else None
        entries.append({'instance_id':ident,'n':n,'source_commit':sources['commit'],'source_url':records[pk.name]['url'],
          'source_path':str(pk),'source_sha256':sha(pk),'source_certificate_path':str(cert),'source_certificate_sha256':sha(cert),
          'coordinates_path':str(numeric_path),'coordinates_sha256':sha(numeric_path),'seed_state_path':str(state_path),'seed_state_sha256':sha(state_path),
          'source_rational_witness_path':str(exact_path),'source_rational_witness_sha256':sha(exact_path),
          'nominal_source_side':side,'nominal_repaired_side':L,'source_exact_bound_interval':{'lower':cside,'upper':cside},
          'frozen_benchmark_interval':instance['benchmark']['interval'],'stronger_than_entire_frozen_interval':Fraction(cside)<Fraction(instance['benchmark']['interval']['lower']),
          'difference_from_frozen_exact_bound':str(Fraction(cside)-original) if original else None,
          'checkpoint_objective_at_ingestion':checkpoint_objective,'better_than_checkpoint':L<checkpoint_objective if checkpoint_objective else None,
          'source_decimal_certificate_max_float_discrepancy':max_discrepancy,
          'verification_status':'Exact count, unit dimensions, orientation and containment checked; all-pair overlap certification pending.',
          'normalization':'Unit side; source center coordinates in [0,L]^2; seed_state centers shifted by -L/2, then conservative float dilation/recentering. Exact witness converts centers to rotated (0,0)-vertex anchors.',
          'origin':'published original source coordinates, converted; not independently discovered packing'})
    manifest={'frozen_catalog_sha256':sha('catalog/frozen_instances.jsonl'),'source_commit':sources['commit'],'entries':entries,'conversion_process_cpu_seconds':time.process_time()-start,
              'automatic_adoption':False,'note':'No selected source has a stronger bound than the entire frozen comparison interval. Exact source certificates retained but not all-pair replayed.'}
    write(ROOT/'manifest.json',manifest)
    write(ROOT/'evidence_overlay.json',{'frozen_catalog_sha256':manifest['frozen_catalog_sha256'],'instances':[],
      'reason':'No strictly stronger public bound found among six selected files; retain all as provenance-labelled alternative source seeds.',
      'candidates':[{'id':e['instance_id'],'public_bound_interval':e['source_exact_bound_interval'],'comparison':e['stronger_than_entire_frozen_interval']} for e in entries]})
    print(json.dumps({'cpu_seconds':manifest['conversion_process_cpu_seconds'],'entries':[{k:e[k] for k in ['instance_id','nominal_repaired_side','stronger_than_entire_frozen_interval','better_than_checkpoint']} for e in entries]},indent=2))
if __name__=='__main__':main()
