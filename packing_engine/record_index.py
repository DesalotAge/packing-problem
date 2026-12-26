"""Human-readable index of identity-bound, source-audited record bundles."""
import datetime
import hashlib
import json
from fractions import Fraction
from pathlib import Path


def export_index(root):
    root=Path(root);best={};errors=[]
    for path in sorted((root/'results/certified').glob('*/assessment.json')):
        try:
            a=json.loads(path.read_text())
            if a.get('category')!='A':continue
            witness=json.loads((path.parent/'witness.json').read_text())
            certificate=json.loads((path.parent/'certificate.json').read_text())
            instance=json.loads((path.parent/'instance.json').read_text())
            sense=instance['objective']
            digest=hashlib.sha256(json.dumps(witness,sort_keys=True,separators=(',',':')).encode()).hexdigest()
            if not (a.get('valid') and a.get('novelty_verified') and certificate.get('valid')
                    and certificate.get('canonical_binding_valid')
                    and digest==a.get('witness_sha256')==certificate.get('witness_sha256')):
                raise ValueError('Record assessment does not bind a valid canonical certificate')
            value=Fraction(a['certified_objective'])
            if value!=Fraction(certificate['objective']):raise ValueError('Certificate objective mismatch')
            interval=a['benchmark']['interval']
            improves=(value<Fraction(interval['lower']) if sense=='minimize' else value>Fraction(interval['upper']))
            if sense not in ('minimize','maximize') or not improves:
                raise ValueError('Record does not beat the entire reported interval')
            readable=a.get('readable_upper_bound' if sense=='minimize' else 'readable_lower_bound')
            if not readable:
                from .exact_contraction import finite_decimal
                grid=10**14
                numerator=value.numerator*grid+(value.denominator-1 if sense=='minimize' else 0)
                readable=finite_decimal(Fraction(numerator//value.denominator,grid))
            if ((sense=='minimize' and Fraction(readable)<value) or
                    (sense=='maximize' and Fraction(readable)>value)):
                raise ValueError('Displayed bound rounds in the unsupported direction')
            row={'instance_id':a['instance_id'],'n':witness['n'],'family':witness['family'],
                 'objective_sense':sense,
                 'bound':readable,'objective_exact':str(value),'previous_reported':a['benchmark']['value'],
                 'folder':str(path.parent.relative_to(root)),'witness_sha256':digest}
            old=best.get(row['instance_id'])
            if old is None or (value<Fraction(old['objective_exact']) if sense=='minimize' else value>Fraction(old['objective_exact'])):
                best[row['instance_id']]=row
        except (OSError,ValueError,KeyError,TypeError) as error:
            errors.append({'path':str(path.relative_to(root)),'error':str(error)})
    groups=[('Equal unit circles in a circle','circles_in_circle','R'),
            ('Equal unit circles in a square','circles_in_square','L'),
            ('Circles with prescribed radii 1, 2, ..., n in a square','heterogeneous_circles_in_square','L'),
            ('Variable-radius circles in a unit square','variable_circles_in_square','S')]
    timestamp=datetime.datetime.now(datetime.timezone.utc).isoformat()
    body=f'# Verified published-record improvements — interim snapshot\n\nUpdated {timestamp}. **{len(best)} distinct instances** are listed. The campaign is still running. These are feasible bounds, with exact coordinates and independent certificates; no global optimality or new infinite-family theorem is claimed.\n'
    for title,family,symbol in groups:
        rows=sorted((r for r in best.values() if r['family']==family),key=lambda r:r['n'])
        if not rows:continue
        quantity={'R':'container radius','L':'container side length','S':'sum of packed circle radii'}[symbol]
        direction='lower' if symbol=='S' else 'upper'
        body+=f'\n## {title}\n\n{symbol} denotes the {quantity}.\n\n| Count | Certified {direction} bound | Previous reported bound | Evidence |\n|---:|---:|---:|---|\n'
        for row in rows:
            body+=f"| {row['n']} | {row['bound']} | {row['previous_reported']} | [Coordinates, proof, sources, reproduction](../{row['folder']}/README.md) |\n"
    known={family for title,family,symbol in groups}
    other=[row for row in best.values() if row['family'] not in known]
    if other:
        body+='\n## Other packing instances\n\nDefinitions and normalizations are given in each bundle.\n\n| Instance | Certified bound | Previous reported bound | Evidence |\n|---|---:|---:|---|\n'
        for row in sorted(other,key=lambda r:r['instance_id']):
            relation='≤' if row['objective_sense']=='minimize' else '≥'
            body+=f"| {row['instance_id']} | {relation} {row['bound']} | {row['previous_reported']} | [Proof bundle](../{row['folder']}/README.md) |\n"
    body+='\nThe square-container gains are very small and use full-precision source comparisons. Their bundles additionally prove that no rotation, reflection, translation, or feasible uniform rescaling of either retained published center set matches the new bound. The linked cases give the strongest comparison margins, including these source-coordinate checks. This does not exclude improvements obtained by deforming those old point sets.\n\nThis index checks witness identities, canonical certificate success, objective consistency and upward rounding. Exhaustive geometric and source-proof checkers are preserved in each bundle. Original search configurations remain available beside the exact-contraction cases.\n\nThe unsuccessful infinite-family investigations are documented for [circles](infinite_family_study/report.md) and [squares](square_infinite_family_study/report.md). See the [sprint summary](sprint_summary.md) for campaign status and CPU accounting. Source-audit dates and scope limitations are retained in every dossier.\n'
    if errors:body+=f'\n**Index audit:** {len(errors)} inconsistent or unreadable assessments were omitted; see verified_records.json.\n'
    (root/'reports/verified_records.md').write_text(body)
    data={'updated_at':timestamp,'records':sorted(best.values(),key=lambda r:r['instance_id']),'omitted':errors}
    (root/'reports/verified_records.json').write_text(json.dumps(data,indent=2)+'\n')
    return data


if __name__=='__main__':
    data=export_index(Path(__file__).resolve().parents[1])
    print(json.dumps({'records':len(data['records']),'omitted':data['omitted']}))
