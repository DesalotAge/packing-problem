"""Bounded offline raster seed extraction; no nonlinear packing optimization."""
from __future__ import annotations
import hashlib,json,math,re,time
from pathlib import Path
from urllib.parse import urljoin
import numpy as np
from .search import _polygon_kind,_polygon_container,_polygon_repair,_polygon_witness,atomic_json
from .geometry import polygon_vertices

TARGET_IDS=['tri-in-cir-7','tri-in-cir-12','dom-in-cir-5','tri-in-cir-16','tri-in-squ-5','tri-in-squ-14','tri-in-tri-12','tri-in-pen-6','tri-in-hex-7','tri-in-oct-5',
 'dom-in-cir-11','dom-in-cir-16','dom-in-tri-5','dom-in-tri-15','dom-in-squ-5','dom-in-squ-13','dom-in-hex-6',
 'squ-in-cir-9','squ-in-tri-8','squ-in-hex-6','pen-in-cir-5','pen-in-squ-5','hex-in-cir-8','hex-in-squ-5','oct-in-oct-5',
 'tan-in-cir-5','tan-in-squ-5','l-in-cir-5','L-in-tri-5','tri-in-squ-8']


def prepare_targets():
    catalog={i['id']:i for i in map(json.loads,Path('catalog/instances.jsonl').read_text().splitlines())};targets=[]
    pattern=re.compile(r'(\d+)\.(?:\s*-\s*(\d+)\.)?\s*<br\s*/?>\s*<img\s+[^>]*?src=["\']([^"\']+)',re.I)
    for name in TARGET_IDS:
        instance=catalog[name];source=instance['benchmark']['source_url'];family=source.rstrip('/').split('/')[-1]
        html=Path('catalog/raw/friedman-'+family+'.html').read_text();image=None
        for match in pattern.finditer(html):
            low=int(match[1]);high=int(match[2] or low)
            if low<=instance['n']<=high:image=match[3];break
        if image is None:targets.append({'instance_id':name,'status':'skipped','reason':'No unambiguous HTML number-to-image mapping'});continue
        targets.append({'instance_id':name,'source_url':urljoin(source,image),'source_page':source,
                        'source_image_path':f'results/diagram_seeds/batch_source/{family}-{Path(image).name}'})
    atomic_json('catalog/diagram_seeds/batch_targets.json',{'targets':targets});return targets


def _fit(vertices,canonical):
    """Orientation-preserving similarity fit; enumerate cyclic vertex correspondences."""
    z=vertices[:,0]+1j*vertices[:,1];q=canonical[:,0]+1j*canonical[:,1]
    if np.sum(vertices[:,0]*np.roll(vertices[:,1],-1)-vertices[:,1]*np.roll(vertices[:,0],-1))<0:z=z[::-1]
    best=None
    for shift in range(len(z)):
        zz=np.roll(z,shift);a=np.sum((zz-zz.mean())*np.conj(q-q.mean()))/np.sum(np.abs(q-q.mean())**2)
        translation=zz.mean()-a*q.mean();residual=float(np.sqrt(np.mean(np.abs(zz-(translation+a*q))**2)))
        if best is None or residual<best[0]:best=(residual,translation,a)
    return best


def _approx(contour,count,convex=True):
    import cv2
    if convex:contour=cv2.convexHull(contour)
    perimeter=cv2.arcLength(contour,True)
    for epsilon in (.008,.012,.016,.02,.025,.03,.04):
        polygon=cv2.approxPolyDP(contour,epsilon*perimeter,True).reshape(-1,2)
        if len(polygon)==count:return polygon.astype(float)
    raise ValueError(f'Could not recover exactly {count} polygon corners')


def extract_target(instance,target):
    from PIL import Image
    import cv2
    cv2.setNumThreads(1)
    kind=_polygon_kind(instance);container,sides=_polygon_container(instance);n=instance['n']
    pixels=np.asarray(Image.open(target['source_image_path']).convert('RGB'),dtype=np.int16)
    hi=pixels.max(axis=2);lo=pixels.min(axis=2);colored=(hi-lo>20)&(lo>60)&(hi>130);gray=(hi-lo<8)&(hi>140)&(hi<230)
    mask=(colored if np.count_nonzero(colored)>100*n else gray).astype(np.uint8)
    count,labels,stats,centers=cv2.connectedComponentsWithStats(mask,connectivity=4)
    minimum=max(30,pixels.shape[0]*pixels.shape[1]/(n*100))
    components=[j for j in range(1,count) if stats[j,4]>minimum]
    segmentation='broad colored/gray mask'
    if len(components)!=n:
        # Thin antialiased outlines can connect faces under broad thresholds.
        # Prefer the most frequent non-white interior color, then a one-pixel core.
        palette=Image.fromarray(pixels.astype(np.uint8)).getcolors(maxcolors=pixels.shape[0]*pixels.shape[1])
        colors=sorted([(frequency,color) for frequency,color in palette if min(color)>70 and min(color)<242],reverse=True)
        if colors:
            dominant=np.asarray(colors[0][1])
            for tolerance,erosion in [(2,0),(0,0),(2,1)]:
                candidate=(np.max(np.abs(pixels-dominant),axis=2)<=tolerance).astype(np.uint8)
                if erosion:candidate=cv2.erode(candidate,np.ones((3,3),np.uint8))
                cc,ll,ss,xx=cv2.connectedComponentsWithStats(candidate,connectivity=4)
                comp=[j for j in range(1,cc) if ss[j,4]>minimum]
                if len(comp)==n:
                    mask,labels,stats,components=candidate,ll,ss,comp
                    segmentation=f'dominant interior RGB {dominant.tolist()}, tolerance {tolerance}, erosion {erosion}'
                    break
    if len(components)!=n:raise ValueError(f'Face count {len(components)} differs from exact expected {n} after bounded palette attempts')
    canonical=polygon_vertices(kind);m=len(canonical);fits=[]
    for index in components:
        ys,xs=np.nonzero(labels==index);points=np.column_stack((xs,ys)).astype(np.float32)
        if m==3:vertices=cv2.minEnclosingTriangle(points)[1].reshape(3,2).astype(float)
        elif kind in ('unit_square','domino'):vertices=cv2.boxPoints(cv2.minAreaRect(points)).astype(float)
        else:
            contours,_=cv2.findContours((labels==index).astype(np.uint8),cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)
            contour=max(contours,key=cv2.contourArea);vertices=_approx(contour,m,convex=kind!='l_tromino')
        math_vertices=vertices.copy();math_vertices[:,1]*=-1
        residual,translation,a=_fit(math_vertices,canonical);scale=abs(a)
        if residual/scale>.065:raise ValueError(f'Face {index} shape residual {residual/scale:.3g} exceeds 6.5% unit edge')
        # Fitted-area check rejects an unrelated cavity approximating the requested outline.
        area=abs(cv2.contourArea(vertices.astype(np.float32)));expected=abs(cv2.contourArea((canonical*scale).astype(np.float32)))
        if not .84<area/expected<1.16:raise ValueError('Face area inconsistent with canonical shape')
        fits.append({'component':index,'translation_pixels':[translation.real,translation.imag],'angle':float(np.angle(a)),
                     'unit_edge_pixels':float(scale),'vertex_rms_pixels':residual,'relative_vertex_rms':residual/scale,
                     'pixel_vertices':vertices.tolist(),'area_pixels':int(stats[index,4])})
    scale=float(np.median([f['unit_edge_pixels'] for f in fits]))
    spread=(max(f['unit_edge_pixels'] for f in fits)-min(f['unit_edge_pixels'] for f in fits))/scale
    if spread>.12:raise ValueError('Object edge scale spread exceeds 12%; segmentation ambiguous')
    # Recover global container orientation from its outer convex hull, not from the benchmark.
    ys,xs=np.nonzero(lo<245);outer=np.column_stack((xs,ys)).astype(np.float32)
    if container=='circle':
        center,_=cv2.minEnclosingCircle(outer);center=np.array([center[0],-center[1]]);theta=0.
    else:
        if container=='square':vertices=cv2.boxPoints(cv2.minAreaRect(outer)).astype(float);canonical_container=polygon_vertices('unit_square')
        else:vertices=_approx(outer.reshape(-1,1,2),sides);canonical_container=polygon_vertices(sides)
        vertices[:,1]*=-1;residual,t,a=_fit(vertices,canonical_container)
        if residual/abs(a)>.04:raise ValueError('Container orientation fit ambiguous')
        center=np.array([t.real,t.imag]);theta=float(np.angle(a))
    c,s=math.cos(theta),math.sin(theta);rotation=np.array([[c,-s],[s,c]])
    poses=np.array([[*((np.array(f['translation_pixels'])-center)/scale@rotation),f['angle']-theta] for f in fits])
    repaired,size=_polygon_repair(poses,kind,container,sides)
    return {'instance_id':instance['id'],'seed':3101,'best_poses':repaired.tolist(),'best_size':size,
            'origin':'image-derived numerical estimates','source_url':target['source_url'],'source_image_path':target['source_image_path'],
            'source_image_sha256':hashlib.sha256(Path(target['source_image_path']).read_bytes()).hexdigest(),
            'segmentation':segmentation,'expected_count':n,'detected_count':len(components),'unit_edge_pixels_median':scale,'unit_edge_relative_spread':spread,
            'container_rotation_radians':theta,'fit_diagnostics':fits,'certificate_status':'not yet independently verified',
            'witness':_polygon_witness(repaired,kind,size,container,sides,instance)}


def extract_batch():
    started=time.process_time();catalog={i['id']:i for i in map(json.loads,Path('catalog/instances.jsonl').read_text().splitlines())}
    targets=json.loads(Path('catalog/diagram_seeds/batch_targets.json').read_text())['targets'];entries=[];skipped=[]
    for target in targets:
        if time.process_time()-started>4.5:
            skipped.append({'instance_id':target['instance_id'],'reason':'5 CPU-second extraction cap'});continue
        if target.get('status')=='skipped':skipped.append(target);continue
        try:
            state=extract_target(catalog[target['instance_id']],target);path=f"results/diagram_seeds/batch/{target['instance_id']}.json";atomic_json(path,state)
            entries.append({'instance_id':target['instance_id'],'source_url':state['source_url'],'source_image_path':state['source_image_path'],
                            'source_image_sha256':state['source_image_sha256'],'digitized_state_path':path,
                            'digitized_state_sha256':hashlib.sha256(Path(path).read_bytes()).hexdigest(),'nominal_objective':state['best_size'],
                            'origin':'image-derived numerical estimates','certificate_status':'not yet independently verified',
                            'detected_count':state['detected_count'],'max_relative_fit_residual':max(f['relative_vertex_rms'] for f in state['fit_diagnostics']),
                            'unit_edge_relative_spread':state['unit_edge_relative_spread']})
        except (ValueError,OSError,TypeError,KeyError) as error:skipped.append({'instance_id':target['instance_id'],'reason':str(error)})
    report={'version':1,'design':'At most30 deterministic small-instance targets, colored-face segmentation and canonical similarity fitting only; no nonlinear packing optimization and no novelty claims.',
            'entries':entries,'skipped':skipped,'measured_process_cpu_seconds':time.process_time()-started}
    atomic_json('catalog/diagram_seeds/batch_candidates.json',report);atomic_json('reports/diagram_seed_batch.json',report)
    print(json.dumps({'accepted':len(entries),'skipped':skipped,'cpu_seconds':report['measured_process_cpu_seconds']},indent=2))

if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser();parser.add_argument('--prepare',action='store_true');args=parser.parse_args()
    if args.prepare:print(json.dumps(prepare_targets(),indent=2))
    else:extract_batch()
