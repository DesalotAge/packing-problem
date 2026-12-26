"""Extract selected public competitor seeds without altering frozen catalogue.

Run python3 -m packing_engine.sources.extract_public_seeds after obtaining the release
archive named in catalog/extra_seeds/vidit-manifest.json. No code from the
archive is executed and only four explicitly named data members are read.
"""
from pathlib import Path
from fractions import Fraction as F
from datetime import datetime,timezone
import json,zipfile,hashlib

def main():
    p=Path('catalog/extra_seeds');archive=p/'vidit-packings.zip';entries=[]
    with zipfile.ZipFile(archive) as z:
     for n,source_n in [(1044,1044),(1145,1146),(1246,1246),(1364,1364)]:
      name=f'cci{source_n}.pck';raw=z.read(name);rp=p/f'vidit-{name}';rp.write_bytes(raw);lines=raw.decode().splitlines();rho=F(lines[0]);pts=[line.split() for line in lines[2:] if line.strip()];assert len(pts)==source_n and all(len(x)==2 for x in pts)
      witness={'family':'circles_in_circle','n':n,'container':{'radius':str(1/rho)},'objects':[{'x':str(F(x)/rho),'y':str(F(y)/rho),'r':'1'} for x,y in pts[:n]],'source_url':'https://github.com/vidigoat/optimization-records/releases/download/v1.0/packings.zip','source_member':name,'source_author':lines[1],'source_radius':str(rho),'seed_status':'uncertified public numerical construction; exact rescaling of source decimals','transfer':'none' if n==source_n else 'remove final source object, preserve first1145','orientation':'circles are rotation invariant'}
      out=p/f'vidit-cci-{n}.json';out.write_text(json.dumps(witness,indent=2)+'\n');entries.append({'id':f'cci-{n}','source_n':source_n,'source_member':name,'raw_path':str(rp),'raw_sha256':hashlib.sha256(raw).hexdigest(),'coordinates_path':str(out),'coordinates_sha256':hashlib.sha256(out.read_bytes()).hexdigest(),'normalization':'unit packed radii, circular container centered at origin; source unit-container coordinates divided exactly by source rho','certification':'not independently certified'})
    result={'created_at':datetime.now(timezone.utc).isoformat(),'archive':str(archive),'archive_sha256':hashlib.sha256(archive.read_bytes()).hexdigest(),'archive_bytes':archive.stat().st_size,'source_url':'https://github.com/vidigoat/optimization-records/releases/download/v1.0/packings.zip','entries':entries}
    (p/'vidit-manifest.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(entries,indent=2))

if __name__ == "__main__": main()
