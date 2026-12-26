"""Provenance-preserving ingestion of public geometric-packing benchmark tables.

Every numeric benchmark retains the printed precision and a conservative interval.
Coordinates are starting guesses only: ingestion does not certify feasibility.
Run: python -m packing_engine.catalogue [--refresh] [--circles-only]
"""
from __future__ import annotations
import argparse, datetime, hashlib, html, json, math, re, time
from decimal import Decimal, localcontext
from pathlib import Path
from fractions import Fraction
from urllib.parse import urljoin
import requests

ROOT = Path(__file__).resolve().parents[1]
D = Decimal

def decimal_scalar(value):
    f=Fraction(str(value))
    with localcontext() as ctx:
        ctx.prec=100
        return str(D(f.numerator)/D(f.denominator))

def clean(s):
    return re.sub(r'\s+', ' ', html.unescape(re.sub('<[^>]+>', ' ', s))).strip()

def printed_interval(value, truncated=False):
    with localcontext() as ctx:
        ctx.prec=max(100,len(value)+10)
        v=D(value); step=D(1).scaleb(v.as_tuple().exponent)
        return {'lower':str(v if truncated else v-step), 'upper':str(v+step),
                'policy':'truncated displayed decimal [v,v+ulp]' if truncated else 'conservative displayed decimal [v-ulp,v+ulp]'}

class Catalogue:
    def __init__(self, root=ROOT, refresh=False):
        self.root=Path(root); self.refresh=refresh; self.instances=[]; self.excluded=[]
        self.snapshots=[]
        for p in ['catalog/raw','catalog/coordinates']: (self.root/p).mkdir(parents=True,exist_ok=True)
    def fetch(self,url,name=None):
        name=name or hashlib.sha256(url.encode()).hexdigest()[:20]+'.txt'
        p=self.root/'catalog/raw'/name
        if self.refresh or not p.exists():
            r=requests.get(url,timeout=45); r.raise_for_status(); p.write_bytes(r.content)
        b=p.read_bytes(); digest=hashlib.sha256(b).hexdigest()
        archive=self.root/'catalog/raw/sha256'/digest; archive.parent.mkdir(exist_ok=True)
        if not archive.exists():archive.write_bytes(b)
        self.snapshots.append({'url':url,'path':str(archive.relative_to(self.root)), 'cache_path':str(p.relative_to(self.root)), 'sha256':digest,
            'retrieved_at':datetime.datetime.fromtimestamp(p.stat().st_mtime,datetime.timezone.utc).isoformat(), 'bytes':len(b)})
        return b.decode('utf-8',errors='replace')
    def write_seed(self,ident,seed):
        p=self.root/'catalog/coordinates'/f'{ident}.json'; p.write_text(json.dumps(seed,indent=2)+'\n');return str(p.relative_to(self.root))
    def packomania(self,code,ns):
        url=f'https://www.packomania.com/{code}/{code}.html'; text=self.fetch(url,code+'.html')
        rows={}
        for row in re.findall(r'<tr\b[^>]*>(.*?)</tr>',text,re.S|re.I):
            cells=re.findall(r'<td\b[^>]*>(.*?)</td>',row,re.S|re.I)
            if len(cells)<2:continue
            match=re.search(rf'name="{code}(\d+)"',cells[0])
            if match:rows[int(match[1])]=cells
        ratio_text=self.fetch(f'https://www.packomania.com/{code}/txt/ratio.txt',code+'-ratio.txt') if code!='csqv' else ''
        ratios={int(f[0]):f[1] for line in ratio_text.splitlines() if (f:=line.split()) and f[0].isdigit()}
        variable=code=='csqv'; prescribed=code in ['ccin','csqn']; circle=code in ['cci','ccin']
        family=('variable_' if variable else '')+'circles_in_'+('circle' if circle else 'square')
        for n in ns:
            cells=rows.get(n)
            if not cells: self.excluded.append({'source':url,'n':n,'reason':'row unavailable'});continue
            if re.search(r'<(?:strong|b)>',cells[1],re.I):
                self.excluded.append({'source':url,'n':n,'reason':'source marks global optimum proved'});continue
            value=clean(cells[1]); original_interval=printed_interval(value)
            with localcontext() as ctx:
                ctx.prec=70
                if variable:
                    bound=value; interval=original_interval; factor=D(1)
                else:
                    # Source radius is largest circle radius for prescribed i=1..n.
                    numer=D(n if prescribed else 1); factor=numer/D(value)
                    bound=str(factor); interval={'lower':str(Fraction(numer)/Fraction(original_interval['upper'])), 'upper':str(Fraction(numer)/Fraction(original_interval['lower'])), 'policy':'reciprocal transform of source radius interval'}
                if not variable and n in ratios:
                    ratio_interval=printed_interval(ratios[n]); lower=max(Fraction(interval['lower']),Fraction(ratio_interval['lower'])); upper=min(Fraction(interval['upper']),Fraction(ratio_interval['upper']))
                    if lower>upper:raise ValueError(f'Inconsistent source radius/ratio: {code} {n}')
                    bound=ratios[n]; interval={'lower':str(lower),'upper':str(upper),'policy':'intersection of reciprocal source-radius interval and source-ratio interval'}
                ident=f'{code}-{n}'
                coordurl=f'https://www.packomania.com/{code}/txt/{code}{n}.txt'
                coords=self.fetch(coordurl,f'{code}{n}.txt')
                raw=[]
                for line in coords.splitlines():
                    fields=line.split()
                    if fields and fields[0].isdigit() and len(fields)>=3: raw.append(fields)
                if len(raw)!=n:raise ValueError(f'{ident}: expected {n} coordinates, found {len(raw)}')
                objects=[]
                for i,f in enumerate(raw):
                    x,y=D(f[1]),D(f[2]); shift=D(0) if circle else D('0.5')
                    radius=D(f[3]) if variable else D(i+1 if prescribed else 1)
                    objects.append({'x':str((x+shift)*factor),'y':str((y+shift)*factor),'r':str(radius)})
                container={'radius' if circle else 'side':str(factor)}
                seed={'family':family,'n':n,'container':container,'objects':objects,
                      'source_url':coordurl,'radii_mode':'variable' if variable else ('prescribed' if prescribed else 'equal'),'prescribed_radii':[str(i) for i in range(1,n+1)] if prescribed else None,'certified':False,'normalization':'circle center (0,0)' if circle else 'square [0,L]^2'}
                path=self.write_seed(ident,seed)
            description=(f'Pack {n} circles of arbitrary positive radii in [0,1]^2, maximizing their sum.' if variable else
                f'Pack {n} circles with radii '+('1,2,...,n' if prescribed else 'all 1')+' into the smallest '+('circle centered at the origin (minimize radius).' if circle else 'axis-aligned square [0,L]^2 (minimize side L).'))
            instance={'id':ident,'family':family,'group':'C' if variable or prescribed else ('A' if circle else 'B'),'n':n,
                'definition':description,'objective':'maximize' if variable else 'minimize','objective_quantity':'sum_radii' if variable else ('container_radius' if circle else 'container_side'),
                'normalization':seed['normalization'],'radii_mode':'variable' if variable else ('prescribed' if prescribed else 'equal'),
                'benchmark':{'value':bound,'interval':interval,'source_value':value,'source_quantity':'sum of radii' if variable else ('largest circle radius' if prescribed else 'common circle radius'),
                'source_interval':original_interval,'source_url':url,'coordinate_url':coordurl,'reference':clean(cells[-1]),'proof_status':'best_known_not_marked_proved'},
                'coordinates_path':path,'coordinates_status':'downloaded_uncertified_decimal_seed','source_timestamp':self.snapshots[-2]['retrieved_at']}
            if prescribed:instance['radii']=[str(i) for i in range(1,n+1)]
            self.instances.append(instance)
    def friedman(self,shape,container,quota,group):
        url=f'https://erich-friedman.github.io/packing/{shape}in{container}/'
        try:text=self.fetch(url,f'friedman-{shape}in{container}.html')
        except requests.RequestException as e:
            self.excluded.append({'source':url,'reason':str(e)});return
        candidates=[]
        for table in re.findall(r'<table\b[^>]*>(.*?)</table>',text,re.S|re.I):
            ns=re.findall(r'<font size=\+3>\s*(\d+)\.',table,re.I)
            rows=re.split(r'</tr\s*>\s*<tr[^>]*>',table,flags=re.I)
            if len(rows)<2:continue
            cells=re.findall(r'<td align=center>(.*?)(?=<td\b|</tr|$)',rows[1],re.S|re.I)
            if len(ns)!=len(cells):
                self.excluded.append({'source':url,'reason':'unparsed table','n':ns});continue
            for n_s,cell in zip(ns,cells):
                n=int(n_s)
                if not 5<=n<=50:continue
                s=clean(cell)
                if re.search(r'proved|proven|trivial|optimal',s,re.I):
                    self.excluded.append({'source':url,'n':n,'reason':'possible proved optimum: '+s});continue
                # Final decimal on value line is the displayed objective (often after exact radical).
                line=clean(re.split(r'<br\s*/?>',cell,flags=re.I)[0])
                nums=re.findall(r'(?<![\w.])(\d*\.\d+)(\+?)',line)
                if not nums:
                    self.excluded.append({'source':url,'n':n,'reason':'no safely parsed decimal objective: '+line});continue
                value,plus=nums[-1]; value='0'+value if value.startswith('.') else value
                candidates.append((n,value,bool(plus),s,line))
        # Spread across low/medium/high n, retaining six or five candidates per shape/container pair.
        chosen=spread(candidates,quota)
        regular={'tri':3,'squ':4,'pen':5,'hex':6,'oct':8}
        names={'tri':'equilateral triangle','squ':'square','pen':'regular pentagon','hex':'regular hexagon','oct':'regular octagon','cir':'circle','dom':'1-by-2 domino','tan':'right-isosceles triangle with unit legs','L':'L-tromino of three unit squares','l':'L-tromino of three unit squares'}
        for n,value,plus,s,line in chosen:
            # Friedman 'unit polygon' uses unit side. For tans the page must explicitly confirm legs.
            if shape=='tan' and not re.search(r'(unit.*(?:leg|isosceles)|isosceles.*unit|leg(?:s)? 1)',clean(text[:1800]),re.I):
                self.excluded.append({'source':url,'n':n,'reason':'tan normalization not unambiguously recovered'});continue
            ident=f'{shape}-in-{container}-{n}'
            self.instances.append({'id':ident,'family':'polygons_in_'+('circle' if container=='cir' else ('square' if container=='squ' else ('nonconvex' if container=='L' else 'polygon'))),
                'group':group,'n':n,'definition':f'Pack {n} congruent {names[shape]}s into a {names[container]}, minimizing '+('radius' if container=='cir' else 'side length')+'. Definition text: '+clean(text.split('<TABLE')[0]),
                'objective':'minimize','objective_quantity':'container_radius' if container=='cir' else 'container_side','normalization':'unit object side; container radius for circle, side for regular polygon',
                'shape':{'kind':'regular_polygon','sides':regular[shape],'side':'1'} if shape in regular else {'kind':{'dom':'domino','tan':'right_isosceles_triangle','L':'l_tromino','l':'l_tromino'}[shape],'unit':'1'},
                'container_shape':{'kind':'circle'} if container=='cir' else ({'kind':'l_tromino'} if container=='L' else {'kind':'regular_polygon','sides':regular[container]}),
                'benchmark':{'value':value,'interval':printed_interval(value,plus),'source_url':url,'proof_status':'best_known_no_optimality_claim_in_entry','reference':s,'printed_expression':line},
                'coordinates_path':None,'coordinates_status':'diagram_only_no_coordinate_link_found','source_timestamp':self.snapshots[-1]['retrieved_at']})
    def squares(self,quota=60):
        import yaml
        base='https://raw.githubusercontent.com/jlevy/squares/main/packing/'
        manifest=json.loads(self.fetch(base+'atlas/known-best/manifest.json','squares-manifest.json'))
        frontier=self.fetch('https://squaremath.org/frontier.html','square-frontier.html')
        open_ns={int(n) for n in re.findall(r'<tr id="n-(\d+)"[^>]*data-status="open"',frontier)}
        entries=[e for e in manifest['atlas']['entries'] if 100<=e['n']<=324 and e['n'] in open_ns]
        for e in spread(entries,quota):
            n=e['n']; ident=f'squares-{n}'; md=self.fetch(base+e['frontier_path'],f'square{n}.md')
            case=yaml.safe_load(md.split('---',2)[1])['packing']; b=case['reported_upper_bound']; value=b['value']
            witness=self.fetch(base+e['witness']['path'],f'square{n}.yaml'); w=yaml.safe_load(witness)['witness']
            def scalar(value):
                if not isinstance(value,list):return decimal_scalar(value)
                interval=w['scalar']['isolating_interval']
                with localcontext() as ctx:
                    ctx.prec=100; alpha=(D(decimal_scalar(interval[0]))+D(decimal_scalar(interval[1])))/2; out=D(0)
                    for coefficient in reversed(value):out=out*alpha+D(decimal_scalar(coefficient))
                    return str(out)
            objects=[]
            for o in w['squares']:
                if 'center' in o:
                    angle=o.get('angle')
                    if angle is None:
                        basis=o['basis'];angle=math.degrees(math.atan2(float(scalar(basis[1])),float(scalar(basis[0]))))
                    obj={'x':scalar(o['center'][0]),'y':scalar(o['center'][1]),'angle_degrees':str(angle),'side':'1'}
                    if 'basis' in o:obj['source_basis']=o['basis']
                elif 'corners' in o:
                    corners=[[Fraction(scalar(v)) for v in xy] for xy in o['corners']]; x=sum(p[0] for p in corners)/4;y=sum(p[1] for p in corners)/4
                    angle=math.degrees(math.atan2(float(corners[1][1]-corners[0][1]),float(corners[1][0]-corners[0][0])))
                    with localcontext() as ctx:
                        ctx.prec=80; xs=str(D(x.numerator)/D(x.denominator)); ys=str(D(y.numerator)/D(y.denominator))
                    obj={'x':xs,'y':ys,'angle_degrees':str(angle),'side':'1','source_corners':o['corners']}
                else:raise ValueError('Unsupported witness representation '+str(w.get('representation')))
                objects.append(obj)
            seed={'family':'squares_in_square','coordinate_reference':'center','n':n,'container':{'side':scalar(w['side'])},'objects':objects,'certified':False,'source_url':base+e['witness']['path']}
            path=self.write_seed(ident,seed)
            self.instances.append({'id':ident,'family':'squares_in_square','group':'F','n':n,'definition':f'Pack {n} unit squares, with independent rotations, in [0,L]^2 minimizing L.','objective':'minimize','objective_quantity':'container_side','normalization':'unit object side; lower-left origin; angles degrees',
                'shape':{'kind':'regular_polygon','sides':4,'side':'1'},'container_shape':{'kind':'regular_polygon','sides':4},
                'benchmark':{'value':value,'interval':printed_interval(value),'exact_form':b.get('exact_form'),'source_url':f'https://squaremath.org/cases/{n}.html','data_url':base+e['frontier_path'],'proof_status':case['status'],'reference':b.get('source_key'),'source_record':b},'coordinates_path':path,'coordinates_status':'downloaded_published_witness_independent_verification_pending','source_timestamp':self.snapshots[-1]['retrieved_at']})
    def arena_crosscheck(self):
        mapping={'cci':'circle-circle-packing','csq':'square-circle-packing','ccin':'graduated-circles-in-circle','csqn':'graduated-circles-in-square','csqv':'sum-of-radii'}
        data={}
        for prefix,slug in mapping.items():
            url=f'https://minmaxarena.com/data/{slug}.json'
            j=json.loads(self.fetch(url,'arena-'+slug+'.json'))
            data[prefix]=(url,j,{int(z['parameters']['n']):z for z in j['instances']})
        retained=[]
        for inst in self.instances:
            prefix=inst['id'].split('-')[0]
            if prefix not in data or inst['n'] not in data[prefix][2]:retained.append(inst);continue
            url,j,rows=data[prefix]; row=rows[inst['n']]
            if row.get('settled'):
                self.excluded.append({'id':inst['id'],'source':url,'reason':'Arena marks settled/proven; excluded conservatively','knownBest':row.get('knownBest')});continue
            alternatives=[]
            score=row.get('scoreDisplay')
            if score:
                v=Fraction(score); value=v if prefix not in ['cci','csq'] else 1/v
                score_interval=printed_interval(score);sl=Fraction(score_interval['lower']);sh=Fraction(score_interval['upper'])
                if prefix in ['cci','csq']:sl,sh=1/sh,1/sl
                alternatives.append({'value':str(value),'interval':{'lower':str(sl),'upper':str(sh)},'kind':'site-reported finite-grid construction; display conservatively enclosed by one last-place unit','score_stored':row.get('scoreStored'),'score_display':score})
            known=row.get('knownBest') or {}
            if known.get('range'):
                lo=Fraction(known['range']['lower']);hi=Fraction(known['range']['upper'])
                if prefix in ['cci','csq']:lo,hi=1/hi,1/lo
                alternatives.append({'value':str((lo+hi)/2),'interval':{'lower':str(lo),'upper':str(hi)},'kind':'cited external benchmark','reference':known})
            b=inst['benchmark']; b['cross_checks']=[{'url':url,'generated_at':j['generatedAt'],'instance':row['instanceId'],'alternatives':alternatives}]
            intervals=[b['interval']]+[a['interval'] for a in alternatives]
            choose=min if inst['objective']=='minimize' else max
            lo=choose(Fraction(z['lower']) for z in intervals);hi=choose(Fraction(z['upper']) for z in intervals)
            b['interval']={'lower':str(lo),'upper':str(hi),'policy':'best public bound across primary source and live Arena cross-check, exact rational endpoints'}
            nominal=choose([Fraction(b['value'])]+[Fraction(a['value']) for a in alternatives]); b['primary_source_value']=b['value'];b['value']=decimal_scalar(nominal)
            if not lo<=nominal<=hi:b['value']=decimal_scalar((lo+hi)/2)
            b['comparison_note']='Current comparison includes cited primary table and live Arena; use interval endpoint, never nominal float, for novelty.'
            retained.append(inst)
        self.instances=retained
    def save(self):
        cat=self.root/'catalog'
        (cat/'instances.jsonl').write_text(''.join(json.dumps(x,sort_keys=True)+'\n' for x in self.instances))
        snapshots=list({s['url']:s for s in self.snapshots}.values())
        (cat/'source_snapshots.json').write_text(json.dumps({'generated_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'sources':snapshots,'exclusions':self.excluded},indent=2)+'\n')
        (cat/'excluded.jsonl').write_text(''.join(json.dumps(x)+'\n' for x in self.excluded))
        return len(self.instances)

def spread(values,count):
    if len(values)<=count:return values
    return [values[round(i*(len(values)-1)/(count-1))] for i in range(count)]

def recheck_instance(instance, root=ROOT):
    """Fresh public-source comparison; preserve a timestamped audit, never claim novelty here."""
    cat=Catalogue(root=root,refresh=True); prefix=instance['id'].split('-')[0]
    if prefix not in ['cci','csq','ccin','csqn','csqv']:
        raise NotImplementedError('Polygon/square novelty requires manual current-source review of exact bound and scope.')
    cat.packomania(prefix,[instance['n']]);cat.arena_crosscheck()
    stamp=datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    path=Path(root)/'catalog/rechecks'/f"{instance['id']}-{stamp}.json";path.parent.mkdir(exist_ok=True)
    result={'instances':cat.instances,'sources':cat.snapshots,'exclusions':cat.excluded,'checked_at':stamp}
    path.write_text(json.dumps(result,indent=2)+'\n')
    return result

def main():
    p=argparse.ArgumentParser();p.add_argument('--refresh',action='store_true');p.add_argument('--circles-only',action='store_true');a=p.parse_args();c=Catalogue(refresh=a.refresh)
    c.fetch('https://www.packomania.com/','packomania-index.html');c.fetch('https://erich-friedman.github.io/packing/','friedman.html');c.fetch('https://squaremath.org/','squaremath.html');c.fetch('https://minmaxarena.com/en/packing-problems','minmaxarena.html')
    c.packomania('cci',spread(list(range(100,1601)),90)); c.save();print('circle circle',len(c.instances),flush=True)
    c.packomania('csq',spread(list(range(80,401)),60));c.save();print('circle square',len(c.instances),flush=True)
    c.packomania('ccin',spread(list(range(20,201)),40));c.packomania('csqn',spread(list(range(20,101)),40));c.packomania('csqv',spread(list(range(20,201)),40));c.save();print('heterogeneous',len(c.instances),flush=True)
    if not a.circles_only:
        for shape in ['tri','squ','pen','hex','oct']:
            for container in ['cir','tri','squ','pen','hex','oct']:
                if shape=='squ' and container=='squ':continue # separate authoritative Squares Project catalogue
                c.friedman(shape,container,10,'D')
        c.instances=[x for x in c.instances if x['group']!='D']+spread([x for x in c.instances if x['group']=='D'],180)
        c.save();print('regular polygons',len(c.instances),flush=True)
        for shape in ['dom','tan','L']:
            for container in ['cir','tri','squ','hex','L']:
                actual='l' if shape=='L' and container in ['cir','squ'] else shape
                c.friedman(actual,container,10,'E')
        c.instances=[x for x in c.instances if x['group']!='E']+spread([x for x in c.instances if x['group']=='E'],90)
        c.squares(); c.arena_crosscheck(); c.save()
    print('Total',len(c.instances),'excluded',len(c.excluded),flush=True)
if __name__=='__main__':main()
