"""Reconstruct explicitly uncertain numerical seeds from published raster diagrams.

These are measured image fits, NOT source coordinates or admissibility proofs.
Original image bytes and hashes are preserved; independent checking is mandatory.
"""
from __future__ import annotations
import hashlib,json,math,os,time
from pathlib import Path
import numpy as np
from .search import _polygon_repair,_polygon_witness,atomic_json

SOURCES={
 'tri-in-cir-7':('https://erich-friedman.github.io/packing/triincir/tc7.gif','tc7.gif',7,3),
 'tri-in-cir-12':('https://erich-friedman.github.io/packing/triincir/tc12.gif','tc12.gif',12,3),
 'dom-in-cir-5':('https://erich-friedman.github.io/packing/domincir/5.png','5.png',5,'domino'),
}


def extract(instance_id,source_directory='results/diagram_seeds/source'):
    from PIL import Image
    import cv2
    cv2.setNumThreads(1)
    url,filename,n,kind=SOURCES[instance_id];path=Path(source_directory)/filename
    data=path.read_bytes();pixels=np.array(Image.open(path).convert('RGB'),dtype=np.int16)
    maximum=pixels.max(axis=2)
    # Strict colored-interior masks plus FOUR-connectivity separate touching vertices.
    if kind==3:mask=(maximum>130)&(maximum<220)
    else:mask=(pixels[:,:,0]-pixels[:,:,1]>25)&(pixels[:,:,1]>150)&(pixels[:,:,1]<230)
    count,labels,stats,centers=cv2.connectedComponentsWithStats(mask.astype(np.uint8),connectivity=4)
    components=[index for index in range(1,count) if stats[index,cv2.CC_STAT_AREA]>100]
    if len(components)!=n:raise ValueError(f'{filename}: expected {n} colored objects, detected {len(components)}; reconstruction refused')
    image_center=np.array([(pixels.shape[1]-1)/2,(pixels.shape[0]-1)/2]);fits=[];lengths=[]
    for index in components:
        ys,xs=np.nonzero(labels==index);points=np.column_stack((xs,ys)).astype(np.float32)
        if kind==3:
            area,triangle=cv2.minEnclosingTriangle(points);vertices=triangle.reshape(3,2).astype(float)
            center=vertices.mean(axis=0);math_vertices=vertices-center;math_vertices[:,1]*=-1
            order=np.argsort(np.arctan2(math_vertices[:,1],math_vertices[:,0]));math_vertices=math_vertices[order]
            edges=np.linalg.norm(math_vertices-np.roll(math_vertices,-1,axis=0),axis=1)
            if edges.max()/edges.min()>1.07 or area/stats[index,cv2.CC_STAT_AREA]>1.12:
                raise ValueError('Detected face is not an unambiguous near-equilateral triangle')
            z=math_vertices[:,0]+1j*math_vertices[:,1]
            coefficient=np.sum(z*np.exp(-2j*np.pi*np.arange(3)/3))/3
            angle=float(np.angle(coefficient));scale=float(abs(coefficient)*math.sqrt(3))
            fit_residual=float(np.sqrt(np.mean(np.abs(z-coefficient*np.exp(2j*np.pi*np.arange(3)/3))**2)))
            fit={'component':index,'pixel_center':center.tolist(),'angle_radians':angle,'pixel_vertices':vertices.tolist(),
                 'fit_vertex_rms_residual_pixels':fit_residual,'measured_unit_edge_pixels':scale,'edge_ratio':float(edges.max()/edges.min()),'area_pixels':int(stats[index,4])}
        else:
            rect=cv2.minAreaRect(points);center=np.array(rect[0]);vertices=cv2.boxPoints(rect).astype(float)
            edges=np.roll(vertices,-1,axis=0)-vertices;edge_lengths=np.linalg.norm(edges,axis=1);longest=int(np.argmax(edge_lengths));axis=edges[longest]
            short=float(edge_lengths.min());long=float(edge_lengths.max())
            if not 1.9<long/short<2.1:raise ValueError('Detected face is not an unambiguous near-2-by-1 rectangle')
            angle=math.atan2(-axis[1],axis[0]);scale=(short+2*long)/5
            fit_residual=math.sqrt(((long-2*scale)/2)**2+((short-scale)/2)**2)
            fit={'component':index,'pixel_center':center.tolist(),'angle_radians':angle,'pixel_vertices':vertices.tolist(),
                 'fit_vertex_rms_residual_pixels':fit_residual,'measured_unit_edge_pixels':scale,'aspect_ratio':long/short,'area_pixels':int(stats[index,4])}
        fits.append(fit);lengths.append(scale)
    scale=float(np.median(lengths));poses=[]
    for fit in fits:
        center=(np.asarray(fit['pixel_center'])-image_center)/scale;center[1]*=-1;angle=fit['angle_radians']
        if kind=='domino':
            c,s=math.cos(angle),math.sin(angle);center-=np.array([c-.5*s,s+.5*c])
        poses.append([*center,angle])
    repaired,size=_polygon_repair(np.asarray(poses),kind,'circle',None)
    return {'instance_id':instance_id,'seed':2301,'best_poses':repaired.tolist(),'best_size':size,
            'method':'raster_colored_face_fit_not_source_coordinates','source_url':url,'source_path':str(path),
            'source_sha256':hashlib.sha256(data).hexdigest(),'image_dimensions':list(pixels.shape[:2]),
            'pixel_unit_edge_median':scale,'pixel_unit_edge_relative_spread':float((max(lengths)-min(lengths))/scale),
            'detected_object_count':len(components),'fit_diagnostics':fits,
            'uncertainty':'Finite raster resolution and contour/scale fitting; inferred positions and angles are numerical hypotheses only. No precise original coordinates were recovered.'}



def write_manifest(report):
    entries=[]
    def digest(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    for name in SOURCES:
        initial_path=Path(f'results/diagram_seeds/{name}-initial.json')
        if not initial_path.is_file():continue
        initial=json.loads(initial_path.read_text())
        runs=[row for row in report['runs'] if row['instance_id']==name and row['polished_verified']]
        if not runs:continue
        best=min(runs,key=lambda row:row['final_objective']);refined=best['checkpoint'];certificate=refined.replace('.json','.certificate.json')
        entries.append({'instance_id':name,'source_url':initial['source_url'],
                        'source_image_path':initial['source_path'],'source_image_sha256':initial['source_sha256'],
                        'digitized_state_path':str(initial_path),'digitized_state_sha256':digest(initial_path),
                        'best_refined_state_path':refined,'best_refined_state_sha256':digest(refined),
                        'nominal_objective':best['final_objective'],'valid_certificate_path':certificate,
                        'valid_certificate_sha256':digest(certificate),'origin':'image-derived numerical estimates',
                        'object_count':initial['detected_object_count'],'pixel_unit_edge_median':initial['pixel_unit_edge_median'],
                        'max_fit_vertex_rms_residual_pixels':max(f['fit_vertex_rms_residual_pixels'] for f in initial['fit_diagnostics'])})
    atomic_json('catalog/diagram_seeds/manifest.json',{'version':1,
                'warning':'Digitized numerical estimates, not published coordinates. Certificates establish admissibility only; no novelty labels assigned.',
                'entries':entries})


def main(cpu_seconds=2):
    import resource
    resource.setrlimit(resource.RLIMIT_CPU,(25,25))
    from .verify import verify_instance
    from .nonlinear_polygons import run_nonlinear
    started=time.process_time();catalog={i['id']:i for i in map(json.loads,Path('catalog/instances.jsonl').read_text().splitlines())}
    report={'design':'Separately colored faces extracted from original public diagrams, fitted to canonical unit shapes using common edge scale; two deterministic seeds with 2 CPU seconds of joint-angle search each per reconstructed topology.',
            'warning':'Diagram-derived seeds are NOT published coordinates. All mathematical statements depend on independent checking of explicit reconstructed witnesses.',
            'hard_process_cpu_limit':25,'runs':[]}
    for name in SOURCES:
        instance=catalog[name];state=extract(name);kind=SOURCES[name][3]
        state['witness']=_polygon_witness(np.asarray(state['best_poses']),kind,state['best_size'],'circle',None,instance)
        initial_certificate=verify_instance(state['witness'],instance)
        atomic_json(f'results/diagram_seeds/{name}-initial.json',state)
        atomic_json(f'results/diagram_seeds/{name}-initial.certificate.json',initial_certificate)
        for seed in (2301,2302):
            result=run_nonlinear(instance,seed,cpu_seconds,f'results/diagram_seeds/{name}-{seed}-polished.json',state)
            certificate=verify_instance(result['witness'],instance)
            atomic_json(f'results/diagram_seeds/{name}-{seed}-polished.certificate.json',certificate)
            row={'instance_id':name,'seed':seed,'source_url':state['source_url'],'source_sha256':state['source_sha256'],
                 'detected_count':state['detected_object_count'],'pixel_scale':state['pixel_unit_edge_median'],
                 'edge_scale_relative_spread':state['pixel_unit_edge_relative_spread'],
                 'initial_objective':state['best_size'],'initial_verified':initial_certificate['valid'],
                 'final_objective':result['objective'],'polished_verified':certificate['valid'],'verification_errors':certificate['errors'],
                 'search_cpu_seconds':result['cpu_seconds'],'benchmark_interval':instance['benchmark']['interval'],
                 'operators':result['operators'],'checkpoint':f'results/diagram_seeds/{name}-{seed}-polished.json'}
            report['runs'].append(row);report['measured_process_cpu_seconds']=time.process_time()-started
            atomic_json('reports/diagram_seed_pilot.json',report)
    write_manifest(report)
    print(json.dumps(report,indent=2))

if __name__=='__main__':main()
