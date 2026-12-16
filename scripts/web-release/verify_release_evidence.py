#!/usr/bin/env python3
"""Structural gate only: evidence authenticity and independence require human review."""
import argparse,json,re,sys
from pathlib import Path
from urllib.parse import urlsplit
FAMILIES={'iPhone Safari','Android system browser','Tablet','iOS WeChat','Android WeChat'}
AUTO={'http_asset_gate','chromium','webkit','business_paths','failure_paths'}
def check(d):
    errors=[]
    if d.get('standard')!='BSV-WEB-GATE-1.0':errors.append('unknown standard')
    if not re.fullmatch(r'[0-9a-f]{40}',str(d.get('release_commit',''))):errors.append('release commit missing')
    u=urlsplit(str(d.get('staging_url') or ''))
    if u.scheme!='https' or not u.hostname or u.username or u.password or u.query or u.fragment:errors.append('canonical HTTPS staging URL missing')
    if not isinstance(d.get('app'),str) or not d['app'].strip():errors.append('app missing')
    a=d.get('automated',{})
    for k in sorted(AUTO):
        if not isinstance(a.get(k),dict) or a[k].get('status')!='PASS' or not a[k].get('evidence'):errors.append('automation '+k+' missing PASS evidence')
    dev=d.get('devices',[]);families=[x.get('device_family') for x in dev]
    if set(families)!=FAMILIES or len(families)!=len(FAMILIES):errors.append('five distinct device families required')
    for x in dev:
        if x.get('status')!='PASS' or any(not x.get(k) for k in ('device','os','browser_version','date','operator','evidence')):errors.append('device evidence incomplete: '+str(x.get('device_family')))
    if d.get('production_approval') is not True:errors.append('production approval absent')
    if not d.get('independent_review'):errors.append('independent review absent')
    if not d.get('rollback_evidence'):errors.append('rollback evidence absent')
    return errors
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('evidence');a=p.parse_args();errors=check(json.loads(Path(a.evidence).read_text()));print(json.dumps({'status':'BLOCKED' if errors else 'STRUCTURE_PASS_REVIEW_AUTHENTICITY','errors':errors},ensure_ascii=False,indent=2));sys.exit(bool(errors))
