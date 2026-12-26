"""One shared final-stage public-source identity refresh (no geometry/search).

python3 -m packing_engine.analysis.final_source_refresh
Preserves old artifacts. Changed bytes are REVIEW_REQUIRED, never silently
converted into new benchmark claims. Published CPC archive is retained with its
original hash/provenance; it is explicitly not downloaded again in this pass.
"""
from pathlib import Path
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlparse
import hashlib,json,time,urllib.request
ROOT=Path(__file__).resolve().parents[2]

def run():
    start=time.process_time();stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    out=ROOT/'reports/final_source_refresh'/stamp;out.mkdir(parents=True)
    sources={};manifest_paths=[]
    for p in (ROOT/'results/certified').glob('*/novelty_sources/manifest.json'):manifest_paths.append(p)
    manifest_paths += [ROOT/'reports/lai-source-audit/source_manifest.json',ROOT/'reports/muellan-source-audit/source_manifest.json',ROOT/'reports/l_in_l_family_sources/manifest.json']
    for p in manifest_paths:
        data=json.loads(p.read_text());entries=data if isinstance(data,list)else data.get('sources',[])
        for e in entries:
            url=e.get('url');path=ROOT/e.get('path','')
            if not url or not path.is_file():continue
            name=path.name
            primary=any(url==f'https://www.packomania.com/{c}/{c}.html' or url==f'https://www.packomania.com/{c}/txt/ratio.txt'for c in ['cci','csq','csqn'])
            arena=any(url==f'https://minmaxarena.com/data/{slug}.json'for slug in ['circle-circle-packing','square-circle-packing','graduated-circles-in-square'])
            pending=name in ['moki-MANIFEST.csv','moki-README.md','vidigoat-optimization-records-packomania-SUMMARY.tsv','vidigoat-optimization-records-README.md','pending-requests.html']
            author=('raw.githubusercontent.com/INFORMSJoC/2022.0004/'in url and name.endswith('_Sol.txt'))or('raw.githubusercontent.com/muellan/packing/'in url and name in ['equal-circle-R.tsv','prescribed-square-L.tsv','csqn28_83.912977762.pac','csqn43_157.29553485.pac'])
            jet=url=='https://jetpacker.fredfunk.tech/api/categories'or('jetpacker.fredfunk.tech/api/packings?'in url and 'limit=10000'in url and '&n='not in url and 'inner=c&'in url)
            if not any([primary,arena,pending,author,jet]):continue
            s=sources.setdefault(url,{'url':url,'prior_snapshots':[],'scope':'primary'if primary else'public_crosscheck'if arena else'pending'if pending else'original_author'if author else'JetPacker_scope'})
            item={'path':str(path.relative_to(ROOT)),'sha256':e.get('sha256')or hashlib.sha256(path.read_bytes()).hexdigest(),'retrieved_at':e.get('retrieved_at')}
            if item not in s['prior_snapshots']:s['prior_snapshots'].append(item)
    preparation=ROOT/'reports/prepared_unmatched_source_comparisons.json'
    if preparation.exists():
        prepared=json.loads(preparation.read_text());original=json.loads((ROOT/'catalog/source_snapshots.json').read_text())['sources']
        for request in prepared['final_refresh_urls']:
            url=request['url']
            if url in sources:continue
            prior=[{'path':e['path'],'sha256':e['sha256'],'retrieved_at':e.get('retrieved_at')}for e in original if e.get('url')==url]
            sources[url]={'url':url,'prior_snapshots':prior,'scope':'new_round2_candidate_explicit_scope','reason':request['reason']}
    def fetch(item):
        row=dict(item)
        try:
            response=urllib.request.urlopen(urllib.request.Request(item['url'],headers={'User-Agent':'PackingDiscoveryEngine/final-source-audit'}),timeout=35)
            raw=response.read();sha=hashlib.sha256(raw).hexdigest();p=out/(sha+'.raw');p.write_bytes(raw)
            row.update({'retrieved_at':datetime.now(timezone.utc).isoformat(),'sha256':sha,'path':str(p.relative_to(ROOT)),'bytes':len(raw),'status':'UNCHANGED'if sha in {v['sha256']for v in item['prior_snapshots']}else'REVIEW_REQUIRED_CHANGED_BYTES'})
        except Exception as e:row.update({'status':'REVIEW_REQUIRED_FETCH_FAILED','error':str(e),'attempted_at':datetime.now(timezone.utc).isoformat()})
        return row
    with ThreadPoolExecutor(max_workers=4)as pool:rows=list(pool.map(fetch,sources.values()))
    cpcbase=ROOT/'results/certified/cci-488-round-1-seed-2727676723/novelty_sources'
    cpcmanifest=json.loads((cpcbase/'manifest.json').read_text())
    retained=[]
    for name in ['basurto2026-mmc1.zip','basurto2026-sm1.txt','basurto2026-mmc2.txt']:
        e=next(x for x in cpcmanifest if Path(x['path']).name==name);p=cpcbase/name
        actual=hashlib.sha256(p.read_bytes()).hexdigest()
        retained.append({'source_metadata':e,'retained_sha256_matches':actual==e['sha256'],'status':'retained_published_artifact_not_refetched','scope':'CPC2026 circular supplements; original archive and extracted text linkage preserved'})
    result={'created_at':datetime.now(timezone.utc).isoformat(),'sources':rows,'source_count':len(rows),'unchanged_count':sum(x['status']=='UNCHANGED'for x in rows),'review_required':[x['url']for x in rows if x['status']!='UNCHANGED'],'retained_publication_artifacts':retained,'all_refreshed_sources_unchanged':all(x['status']=='UNCHANGED'for x in rows),'no_new_benchmark_values_inferred':True,'cpu_seconds':time.process_time()-start}
    (out/'manifest.json').write_text(json.dumps(result,indent=2)+'\n');(out.parent/'latest.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps({'sources':len(rows),'unchanged':result['unchanged_count'],'review_required':result['review_required'],'cpu_seconds':result['cpu_seconds']},indent=2));return result

if __name__=='__main__':run()
