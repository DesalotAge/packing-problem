"""Diagnostic-only raster core fits; never a packing certificate or optimizer.

Fits t+a*(q+d*e), with complex a, real 0<=d<=1/4. Cyclic and
reversed contour correspondences are enumerated. For fixed d the similarity
is least squares; all stationary roots of its quadratic/quadratic score and
both endpoints are considered. No numerical packing engine is imported.
"""
from pathlib import Path
import hashlib,json,time
import numpy as np

VERSION='l-core-offset-diagnostic-v1'
Q=np.array([0,2,2+1j,1+1j,1+2j,2j],complex)
E=np.array([1+1j,-1+1j,-1-1j,-1-1j,-1-1j,1-1j],complex)


def fit_core(vertices):
    z=vertices[:,0]+1j*vertices[:,1]
    q=Q-Q.mean();e=E-E.mean()
    c=float(np.vdot(q,q).real);d1=float(2*np.vdot(q,e).real);d2=float(np.vdot(e,e).real)
    best=None;baseline=None
    for reverse in (False,True):
        for shift in range(6):
            zz=np.roll(z[::-1] if reverse else z,shift);zc=zz-zz.mean()
            a0=np.vdot(q,zc);a1=np.vdot(e,zc)
            n0=abs(a0)**2;n1=2*(a0.conjugate()*a1).real;n2=abs(a1)**2
            coef=[n2*d1-n1*d2,2*(n2*c-n0*d2),n1*c-n0*d1]
            roots=np.roots(np.trim_zeros(coef,'f')) if any(coef) else []
            ds=[0.,.25]+[float(r.real) for r in roots if abs(r.imag)<1e-10 and 0<=r.real<=.25]
            for delta in ds:
                model=Q+delta*E;centered=model-model.mean()
                a=np.vdot(centered,zc)/np.vdot(centered,centered).real
                translation=zz.mean()-a*model.mean()
                rms=float(np.sqrt(np.mean(abs(zz-translation-a*model)**2)))
                result={'rms':rms,'scale':float(abs(a)),'angle':float(np.angle(a)),
                        'anchor':[float(translation.real),float(translation.imag)],'offset_fraction':delta,
                        'reverse':reverse,'shift':shift}
                if best is None or rms<best['rms']:best=result
                if delta==0 and (baseline is None or rms<baseline['rms']):baseline=result
    return best,baseline


def diagnose(target,expected_count=42,deadline=float('inf')):
    from PIL import Image
    import cv2
    cv2.setNumThreads(1)
    source=Path(target['path']);raw=source.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=target['sha256']:raise ValueError('Source hash mismatch')
    pixels=np.asarray(Image.open(source).convert('RGB'),dtype=np.int16);height,width=pixels.shape[:2]
    palette=Image.fromarray(pixels.astype(np.uint8)).getcolors(maxcolors=width*height)
    colors=sorted([(frequency,color) for frequency,color in palette if min(color)>70 and min(color)<242 and max(color)-min(color)>15],reverse=True)
    minimum=max(20.,width*height/(expected_count*100));selected=None
    for frequency,color in colors[:6]:
        mask=(np.max(np.abs(pixels-np.asarray(color)),axis=2)<=2).astype(np.uint8)
        count,labels,stats,_=cv2.connectedComponentsWithStats(mask,connectivity=4)
        components=[j for j in range(1,count) if stats[j,4]>minimum]
        if len(components)==expected_count:selected=(color,labels,components);break
    if selected is None:raise ValueError('No exact-count dominant-core segmentation')
    color,labels,components=selected;fits=[]
    for index in components:
        if time.process_time()>=deadline:raise TimeoutError('Diagnostic CPU cap')
        contours,_=cv2.findContours((labels==index).astype(np.uint8),cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)
        if len(contours)!=1:raise ValueError('Disconnected component contour')
        contour=contours[0];perimeter=cv2.arcLength(contour,True);vertices=None
        for epsilon in (.008,.012,.016,.02,.025,.03,.04):
            p=cv2.approxPolyDP(contour,epsilon*perimeter,True).reshape(-1,2)
            if len(p)==6:vertices=p.astype(float);break
        if vertices is None:raise ValueError('Cannot recover six core corners')
        vertices[:,1]*=-1
        best,base=fit_core(vertices)
        area=abs(float(np.sum(vertices[:,0]*np.roll(vertices[:,1],-1)-vertices[:,1]*np.roll(vertices[:,0],-1))/2))
        delta=best['offset_fraction'];expected_area=best['scale']**2*(3-8*delta+4*delta*delta)
        fits.append({'component':int(index),'vertices_pixels':vertices.tolist(),'offset_fit':best,'similarity_fit_v1_model':base,
                     'area_pixels':area,'offset_expected_area':expected_area,'offset_area_ratio':area/expected_area,
                     'similarity_area_ratio':area/(3*base['scale']**2)})
    ys,xs=np.nonzero(pixels.min(axis=2)<60);x0,x1,y0,y1=map(float,(xs.min(),xs.max(),ys.min(),ys.max()))
    scales=[x['offset_fit']['scale'] for x in fits];scale=float(np.median(scales))
    base_scales=[x['similarity_fit_v1_model']['scale'] for x in fits];base_scale=float(np.median(base_scales))
    return {'version':VERSION,'status':'Diagnostic image estimates only; no admissibility or source-coordinate claim',
            'source_image':target,'detected_count':len(fits),'expected_count':expected_count,'marker_color':list(color),
            'model':'t+a*(q+d*e), real d in [0,1/4]; global enumeration of cyclic/reversed correspondences and analytic stationary candidates',
            'offset_area_formula':'a_abs^2*(3-8d+4d^2)','fits':fits,
            'median_offset_rms':float(np.median([f['offset_fit']['rms'] for f in fits])),
            'median_similarity_rms':float(np.median([f['similarity_fit_v1_model']['rms'] for f in fits])),
            'offset_scale_median':scale,'offset_scale_relative_spread':(max(scales)-min(scales))/scale,
            'similarity_scale_median':base_scale,'similarity_scale_relative_spread':(max(base_scales)-min(base_scales))/base_scale,
            'estimated_container_S':(x1-x0+y1-y0)/(4*scale),'source_frame_pixels':[x0,y0,x1,y1],
            'hypothesis_poses':[[ (f['offset_fit']['anchor'][0]-x0)/scale,(f['offset_fit']['anchor'][1]+y1)/scale,f['offset_fit']['angle']] for f in fits]}
