"""Shade-inclusive numerical fits of canonical-axis L-in-L source diagrams (v2).

Run inside a reserved numerical worker. Raster estimates are not source
coordinates or feasibility proofs. This adapter never convexifies the L.
"""
from __future__ import annotations
import hashlib,math,time
from pathlib import Path
import numpy as np


VERSION='l-diagram-seed-v2'

def blue_mask(pixels):
    """All coherent blue shades, excluding neutral white/black and yellow."""
    rgb=np.asarray(pixels,dtype=np.int16)
    return ((rgb[...,2]-rgb[...,0]>5)&(rgb[...,1]-rgb[...,0]>3)&(rgb.min(axis=-1)>60)).astype(np.uint8)


def extract(instance,target,deadline=float('inf')):
    from PIL import Image
    import cv2
    from .diagram_batch import _fit,_approx
    from .search import BudgetExpired
    cv2.setNumThreads(1)
    if instance['family']!='polygons_in_nonconvex' or instance['shape']['kind']!='l_tromino':raise ValueError('Only canonical L-in-L source diagrams')
    source=Path(target['path']);raw=source.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=target['sha256']:raise ValueError('Source image hash mismatch')
    with Image.open(source) as image:
        pixels = np.asarray(image.convert('RGB'), dtype=np.int16)
    height, width = pixels.shape[:2]
    n = instance['n']
    if time.process_time()>=deadline:raise BudgetExpired
    mask=blue_mask(pixels)
    minimum=max(20.,width*height/(n*100))
    count,labels,stats,_=cv2.connectedComponentsWithStats(mask,connectivity=4)
    components=[j for j in range(1,count) if stats[j,4]>minimum]
    broad_count=len(components);segmentation='coherent blue connected components'
    # Preserve independent dominant-color core identities while assigning the
    # shaded rim. No object count is invented by splitting an unmarked contour.
    palette=Image.fromarray(pixels.astype(np.uint8)).getcolors(maxcolors=width*height)
    colors=sorted([(frequency,color) for frequency,color in palette if blue_mask(np.array(color)) and min(color)>70 and min(color)<242 and max(color)-min(color)>15],reverse=True)
    marker_color=None
    for frequency,color in colors[:6]:
        if time.process_time()>=deadline:raise BudgetExpired
        core_mask=(np.max(np.abs(pixels-np.asarray(color)),axis=2)<=2).astype(np.uint8)
        cc,cores,cs,_=cv2.connectedComponentsWithStats(core_mask,connectivity=4)
        core_components=[j for j in range(1,cc) if cs[j,4]>minimum]
        if len(core_components)!=n:continue
        from scipy.ndimage import distance_transform_edt
        cores=np.where(np.isin(cores,core_components),cores,0)
        nearest=distance_transform_edt(cores==0,return_distances=False,return_indices=True)
        labels=np.where(mask,cores[tuple(nearest)],0).astype(np.int32)
        components=core_components;marker_color=list(color)
        segmentation='blue-shade nearest-core expansion from exact-count dominant-color markers'
        break
    if len(components)!=n:raise ValueError(f'Blue-shade component count {len(components)} differs from exact expected {n}')
    # The prepared source set uses canonical axis-aligned frames. Guard both the
    # square outer dimensions and the empty upper-right notch before applying it.
    ys,xs=np.nonzero(pixels.min(axis=2)<60)
    if not len(xs):raise ValueError('No dark source outline')
    x0,x1=float(xs.min()),float(xs.max());y0,y1=float(ys.min()),float(ys.max())
    if min(x1-x0,y1-y0)<=0 or abs((x1-x0)/(y1-y0)-1)>.04:raise ValueError('Outer source frame is not near-square')
    xx=(np.arange(width)[None,:]>(x0+x1)/2+2);yy=(np.arange(height)[:,None]<(y0+y1)/2-2)
    if np.count_nonzero(mask & xx & yy)>max(3,np.count_nonzero(mask)*.0001):raise ValueError('Source notch orientation is not canonical upper-right')
    outline=np.array([(0,0),(2,0),(2,1),(1,1),(1,2),(0,2)],float);fits=[]
    for index in components:
        if time.process_time()>=deadline:raise BudgetExpired
        contours,_=cv2.findContours((labels==index).astype(np.uint8),cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)
        if len(contours)!=1:raise ValueError('Grown marker contains disconnected contour fragments')
        contour=max(contours,key=cv2.contourArea);vertices=_approx(contour,6,convex=False)
        vertices[:,1]*=-1;residual,translation,a=_fit(vertices,outline);scale=abs(a)
        if scale<=0 or residual/scale>.065:raise ValueError('L outline fit residual exceeds 6.5% of unit edge')
        area=abs(cv2.contourArea(vertices.astype(np.float32)))
        if not .84<area/(3*scale*scale)<1.16:raise ValueError('L face area inconsistent with fitted canonical shape')
        fits.append({'component':int(index),'anchor_pixels':[translation.real,translation.imag],'angle':float(np.angle(a)),
                     'unit_edge_pixels':float(scale),'vertex_rms_pixels':float(residual),'relative_vertex_rms':float(residual/scale),'area_ratio':float(area/(3*scale*scale))})
    scale=float(np.median([f['unit_edge_pixels'] for f in fits]));spread=(max(f['unit_edge_pixels'] for f in fits)-min(f['unit_edge_pixels'] for f in fits))/scale
    if spread>.12:raise ValueError('L edge scale spread exceeds 12%')
    poses=np.asarray([[(f['anchor_pixels'][0]-x0)/scale,(f['anchor_pixels'][1]+y1)/scale,f['angle']] for f in fits])
    return {'best_poses':poses.tolist(),'best_size':(x1-x0+y1-y0)/(4*scale),'instance_id':instance['id'],
            'extractor_version':VERSION,'segmentation':segmentation,'marker_color':marker_color,'broad_component_count':broad_count,
            'blue_mask_rule':'b-r>5 and g-r>3 and min(R,G,B)>60; no erosion',
            'guard_thresholds':{'relative_vertex_rms_max':.065,'area_ratio_open_interval':[.84,1.16],'edge_scale_spread_max':.12},
            'origin':'image-derived numerical estimates, not published coordinates','source_image_path':str(source),'source_image_sha256':target['sha256'],
            'source_url':target['url'],'detected_count':len(components),'expected_count':n,'fit_diagnostics':fits,
            'unit_edge_pixels_median':scale,'unit_edge_relative_spread':spread,'source_frame_pixels':[x0,y0,x1,y1],
            'source_notch_orientation':'upper-right after vertical pixel-axis reversal; guarded colored occupancy',
            'certificate_status':'unrepaired numerical hypothesis; independent exact verification required'}
