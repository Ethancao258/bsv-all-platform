"""Run the R5.3.6/R5.3.7 isolated POS suite with temporary synthetic map fixtures.

Example: python3 tests/r537/run_vendor_suite.py --baseline-src /path/to/extracted/src
Synthetic fixtures exist only in the temporary copy and never enter the release payload.
"""
import argparse
import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
INSTALLER=ROOT/'platform/lighthouse/internal-stage/r537-installer'

def synthesize_maps(pos):
    root=pos/'store_layouts';(root/'art').mkdir(parents=True)
    stores=[]
    for code in ('BSVM','BSVS','BSVT','BSVF'):
        mapped=code!='BSVF'
        stores.append({'store_id':code,'name':'Isolated fixture '+code,'district':'TEST_FIXTURE','business_type':'offline-test','design_max_guests':100,'layout_file':code+'.json' if mapped else None})
        if not mapped:continue
        count=17 if code=='BSVT' else 3
        ids=[f'{code}-SEAT-{i+1:04d}' for i in range(count)]
        gid=code+'-GROUP-0001' if code in ('BSVM','BSVT') else None
        seats=[]
        for i,sid in enumerate(ids):
            row={'id':sid,'label':f'T{i+1:02d}','kind':'TABLE','x':10+i%8*10,'y':10+i//8*20,'order':i+1,'is_secondary':i==1 and gid is not None}
            if gid and i in (0,1):row['group_id']=gid
            seats.append(row)
        neighbors={sid:{'left':ids[i-1] if i else None,'right':ids[i+1] if i+1<len(ids) else None} for i,sid in enumerate(ids)}
        cfg={'store_id':code,'schema_version':1,'layout_version':1,'background_svg':f'art/{code}.svg','viewport':{'width':1100,'height':580},'orientation':'TEST_FIXTURE','seats':seats,'neighbors':neighbors,'groups':([{'id':gid,'primary_seat':ids[0],'secondary_seat':ids[1],'default_mode':'SPLIT'}] if gid else []),'bathrooms':([{'id':'BSVM-RESTROOM-0001','label':'Test restroom','pin':{'x':50,'y':50},'interval_seconds':1800}] if code=='BSVM' else [])}
        (root/(code+'.json')).write_text(json.dumps(cfg))
        (root/'art'/(code+'.svg')).write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1100 580"></svg>')
    (root/'stores.json').write_text(json.dumps(stores))

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--baseline-src',required=True,type=Path)
    args=parser.parse_args()
    source=args.baseline_src.resolve(strict=True)
    if not (source/'services/api/bsv1/app.py').is_file():raise SystemExit('BASELINE_SOURCE_INVALID')
    sys.path.insert(0,str(INSTALLER))
    import engine as release_engine
    with tempfile.TemporaryDirectory(prefix='r537-offline-suite-') as tmp:
        dest=Path(tmp)/'src';shutil.copytree(source,dest)
        shutil.copy2(ROOT/'services/api/bsv1/app.py',dest/'services/api/bsv1/app.py')
        shutil.copy2(ROOT/'apps/store-console/bsv1/app.js',dest/'apps/store-console/bsv1/app.js')
        pos=dest/'services/api/bsv1';synthesize_maps(pos)
        sys.path.insert(0,str(pos));import bsv_layouts
        hashes={code:bsv_layouts.load_layout(code)[1] for code in ('BSVM','BSVS','BSVT')}
        app=pos/'app.py';text=app.read_text()
        for old,code in [('dc2464539ace91ca7d15c1f014ee5460da857185d8b2d6742366044c8280d8ec','BSVM'),('cb28842bc7280cdfb41949d2fa7560050fcd521ef49be74ba3d2e854d8c1101a','BSVS'),('6596ef114342704f259281597280fb4bd340ca302283d5972817bcc54936f786','BSVT')]:text=text.replace(old,hashes[code])
        app.write_text(text)
        print('SYNTHETIC_MAP_FIXTURES_ONLY',json.dumps(hashes,sort_keys=True))
        results=release_engine.tests(release_engine.load_vendor(),dest)
        print(json.dumps(results,ensure_ascii=False))

if __name__=='__main__':main()
