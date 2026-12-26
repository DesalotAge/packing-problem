"""Offline numerical conversion of preserved square neighbor source witnesses.

No optimization, repairs, benchmark changes, or certification. Algebraic fields
are evaluated at the exact rational midpoint of their source isolating interval.
Only documented center-basis/center-angle unit-square representations accepted.
"""
from fractions import Fraction
import hashlib
import json
import math
from pathlib import Path
from datetime import datetime, timezone
import yaml


def rational(value):
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        raise ValueError('expected exact scalar string/integer, not float or compound value')
    return Fraction(value)


def convert(w, n):
    if w['n'] != n or len(w['squares']) != n or rational(w['square_size']) != 1:
        raise ValueError('count or unit dimension mismatch')
    if w['coordinates']['origin'] != 'lower-left' or w['coordinates']['axes'] != 'x-right-y-up':
        raise ValueError('unsupported coordinate convention')
    field = w['scalar']['kind']; alpha = None
    if field == 'algebraic-number-field':
        lo, hi = map(rational, w['scalar']['isolating_interval'])
        if not lo < hi:
            raise ValueError('invalid isolating interval')
        alpha = (lo+hi)/2
    elif field != 'rational':
        raise ValueError('unsupported scalar field')
    def scalar(value):
        if not isinstance(value, list):
            return rational(value)
        if alpha is None or not value:
            raise ValueError('polynomial scalar requires a declared algebraic field')
        total = Fraction(0)
        for coefficient in reversed(value):
            total = total*alpha+rational(coefficient)
        return total
    side = float(scalar(w['side'])); poses=[]
    if not math.isfinite(side) or side <= 0:
        raise ValueError('invalid side')
    for obj in w['squares']:
        center=obj['center']
        if len(center)!=2:
            raise ValueError('center dimension')
        x,y=map(lambda v:float(scalar(v)),center)
        if 'basis' in obj:
            if len(obj['basis'])!=2:
                raise ValueError('basis dimension')
            c,s=map(lambda v:float(scalar(v)),obj['basis'])
            if abs(c*c+s*s-1)>1e-10:
                raise ValueError('numerical basis norm guard failed')
            theta=math.atan2(s,c)
        else:
            if w['coordinates'].get('angle_unit')!='degrees':
                raise ValueError('angle unit missing')
            theta=math.radians(float(scalar(obj['angle'])))
        pose=[x-side/2,y-side/2,theta]
        if not all(map(math.isfinite,pose)):
            raise ValueError('nonfinite pose')
        poses.append(pose)
    return {'instance_id':f'squares-{n}','source_instance_id':f'squares-{n}',
            'n':n,'best_poses':poses,'best_size':side,'objective':side,
            'coordinate_reference':'unit-square centers; container centered at origin; edge angle radians',
            'source_scalar_kind':field,'source_algebraic_midpoint':str(alpha) if alpha is not None else None,
            'status':'uncertified_numerical_source_seed','optimization_performed':False,'repair_performed':False}


def main():
    root=Path('catalog/extra_seeds/square_neighbors')
    sources=json.loads((root/'sources.json').read_text());entries=[]
    for source in sources['sources']:
        raw=Path(source['path']).read_bytes();h=hashlib.sha256(raw).hexdigest()
        if h!=source['sha256']:
            raise ValueError('source hash mismatch')
        n=source['n'];w=yaml.safe_load(raw)['witness'];state=convert(w,n)
        state.update({'source_path':source['path'],'source_sha256':h,'source_url':source['url']})
        path=root/f'squares-{n}-state.json';path.write_text(json.dumps(state,indent=2)+'\n')
        entries.append({**source,'source_instance_id':f'squares-{n}','target_instance_id':f'squares-{n-1}',
                        'state_path':str(path),'state_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
                        'best_size':state['best_size'],'source_scalar_kind':state['source_scalar_kind'],
                        'source_representation':w['representation'],'coordinate_reference':state['coordinate_reference'],
                        'source_claim':w.get('claim'),'certified_by_this_conversion':False})
    manifest={'created_at':datetime.now(timezone.utc).isoformat(),'conversion_module':'packing_engine.sources.square_neighbor_seeds_v1',
              'purpose':'Published neighboring-count seeds for deletion transfer; no new packing or benchmark claim.',
              'normalization':'Unit squares; center positions subtract half container side; angles in radians.',
              'limitations':'Rational and algebraic source data numerically evaluated without optimization or repair. Source claims preserved, not independently certified here.',
              'entries':entries}
    (root/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    print(json.dumps([{'source':e['source_instance_id'],'target':e['target_instance_id'],'side':e['best_size'],'state':e['state_path']}for e in entries]))


if __name__=='__main__':main()
