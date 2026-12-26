"""Standalone exact obstruction for similarities of a published center set.

For nonnegative weights, sum(w*|p|^2)-|sum(w*p)|^2/sum(w)
is translation invariant and unchanged by an orthogonal transformation.
It scales quadratically with uniform center scaling. A single pair supplies
a necessary lower scale; a positive weighted containment residual excludes
every translation, rotation, reflection and feasible larger scale.
"""
from fractions import Fraction as F
from pathlib import Path
import hashlib,json


def read_source(path,n):
    rows=[]
    for line in Path(path).read_text().splitlines():
        if not line.strip() or line.lstrip().startswith('#'):continue
        pieces=line.split()
        if len(pieces)!=4:raise ValueError('Expected index x y printed_radius')
        index=int(pieces[0]);rows.append((index,F(pieces[1]),F(pieces[2]),F(pieces[3])))
    if [r[0] for r in rows]!=list(range(1,n+1)):raise ValueError('Source radius-order indices mismatch')
    # Radius columns are rounded displays, never substituted for exact radii i.
    ulp=F(1,10**12)
    lower=max((r-ulp)/i for i,x,y,r in rows);upper=min((r+ulp)/i for i,x,y,r in rows)
    if not 0<lower<=upper:raise ValueError('Printed radii inconsistent with common scale and required integer order')
    return rows


def check(folder):
    folder=Path(folder);proof=json.loads((folder/'similarity_exclusion.json').read_text())
    source=folder/proof['source_filename']
    assert hashlib.sha256(source.read_bytes()).hexdigest()==proof['source_sha256']
    n=proof['n'];assert n==191
    instance=json.loads((folder/'canonical_instance.json').read_text())
    assert instance['id']=='ccin-191' and instance['n']==n and instance['radii_mode']=='prescribed'
    assert [F(r) for r in instance['radii']]==list(range(1,n+1))
    assert hashlib.sha256((folder/'canonical_instance.json').read_bytes()).hexdigest()==proof['canonical_instance_file_sha256']
    rows=read_source(source,n);scale=F(proof['scale_lower_bound']);R=F(proof['candidate_radius']);assert scale>0 and R>=n
    i,j=proof['scale_witness_pair'];assert 1<=i<j<=n
    a,b=rows[i-1],rows[j-1];distance2=(a[1]-b[1])**2+(a[2]-b[2])**2
    assert distance2>0 and scale*scale*distance2<=(i+j)**2
    total=F(0);sx=F(0);sy=F(0);quadratic=F(0)
    for item in proof['weights']:
        index=item['index'];weight=F(item['weight']);assert 1<=index<=n and weight>=0
        _,x,y,_=rows[index-1];x*=scale;y*=scale
        total+=weight;sx+=weight*x;sy+=weight*y
        quadratic+=weight*(x*x+y*y-(R-index)**2)
    assert total>0
    residual=quadratic-(sx*sx+sy*sy)/total
    assert residual==F(proof['weighted_residual_exact']) and residual>0
    assert residual/total==F(proof['normalized_residual_exact'])
    candidate=json.loads((folder/'candidate_witness.json').read_text())
    digest=hashlib.sha256(json.dumps(candidate,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    assert digest==proof['candidate_witness_sha256'] and F(candidate['container']['radius'])==R and candidate['n']==n
    certificate=json.loads((folder/'existing_candidate_certificate.json').read_text())
    assert certificate['valid'] and certificate['canonical_binding_valid'] and certificate['witness_sha256']==digest
    assert certificate['instance_sha256']==hashlib.sha256(json.dumps(instance,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    assert F(certificate['objective'])==R
    return {'valid_similarity_exclusion':True,'n':n,'candidate_radius':str(R),'normalized_residual_exact':str(residual/total),
            'candidate_geometry_rechecked':False,'novelty_verified':False,
            'scope':'Every similarity of the exact retained public decimal center set with fixed radii1..191 is excluded at this R. Does not exclude changed center geometry or claim global optimality.'}


if __name__=='__main__':
    print(json.dumps(check(Path(__file__).resolve().parent),indent=2))
