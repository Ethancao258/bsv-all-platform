#!/usr/bin/env python3
"""BSV-WEB-GATE 1.0: non-mutating checks for a real served web entry and explicit assets.
Run on staging with an approved URL; does not certify physical devices or auth workflows.
"""
import argparse, json, re, urllib.request, urllib.parse, sys
from html.parser import HTMLParser
class Page(HTMLParser):
    def __init__(self): super().__init__(); self.assets=[]; self.title=False; self.body=False
    def handle_starttag(self, tag, attrs):
        a=dict(attrs); self.body|=tag=='body'; self.title|=tag=='title'
        if tag=='script' and a.get('src'): self.assets.append((a['src'],'js'))
        if tag=='link' and a.get('rel') in ('stylesheet','manifest') and a.get('href'): self.assets.append((a['href'],'css' if a['rel']=='stylesheet' else 'manifest'))
MIME={'html':{'text/html'},'js':{'text/javascript','application/javascript'},'css':{'text/css'},'wasm':{'application/wasm'},'manifest':{'application/manifest+json','application/json'},'json':{'application/json'}}
def origin(u):
    p=urllib.parse.urlsplit(u); return p.scheme,p.hostname,p.port or (443 if p.scheme=='https' else 80)
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): return None

def inspect(base, assets, *, allow_local=False, opener=None):
    parsed=urllib.parse.urlsplit(base)
    if parsed.username or parsed.password or parsed.query or parsed.fragment or not (parsed.scheme=='https' or allow_local and parsed.scheme=='http' and parsed.hostname in ('127.0.0.1','localhost')): raise ValueError('use canonical HTTPS URL; local HTTP only for isolated tests')
    if not parsed.hostname: raise ValueError('missing host')
    opener=opener or urllib.request.build_opener(NoRedirect()); report=[]; seen=set()
    def fetch(path,kind):
        url=urllib.parse.urljoin(base,path); p=urllib.parse.urlsplit(url)
        if origin(url)!=origin(base) or p.username or p.password: raise ValueError('cross-origin asset: '+path)
        if (url,kind) in seen:return None
        seen.add((url,kind));req=urllib.request.Request(url,headers={'User-Agent':'BSV-Web-Release-Gate/1.0','Accept':'*/*'})
        with opener.open(req,timeout=12) as r:
            if r.status!=200 or r.geturl()!=url:raise ValueError('non-canonical response: '+path)
            mime=r.headers.get_content_type(); disp=r.headers.get('Content-Disposition','');data=r.read(16*1024*1024+1)
            if mime not in MIME[kind] or 'attachment' in disp.lower() or not data or len(data)>16*1024*1024:raise ValueError(f'{kind} response invalid: {path} {mime}')
            if kind=='wasm' and data[:4]!=b'\x00asm':raise ValueError('invalid WASM magic: '+path)
            if kind in ('js','css') and re.match(rb'\s*(?:<!doctype\s+html|<html|<body)',data,re.I):raise ValueError('HTML served as script/style: '+path)
            if kind in ('json','manifest'):json.loads(data)
            report.append({'path':path,'type':mime,'bytes':len(data)})
            return data
    data=fetch(base,'html'); h=Page();h.feed(data.decode('utf-8-sig'))
    if not h.body or not h.title or not re.search(rb'<!doctype\s+html',data,re.I):raise ValueError('not a complete HTML page')
    for path,kind in h.assets+assets:fetch(path,kind)
    return {'status':'HTTP_ASSET_GATE_PASS','checks':report,'physical_device_acceptance':False}
def main():
    p=argparse.ArgumentParser();p.add_argument('url');p.add_argument('--assets',default='[]',help='JSON list of [relative path, kind]');p.add_argument('--allow-local',action='store_true');a=p.parse_args()
    try: print(json.dumps(inspect(a.url,json.loads(a.assets),allow_local=a.allow_local),ensure_ascii=False,indent=2))
    except Exception as e:print(json.dumps({'status':'BLOCKED','error':str(e)},ensure_ascii=False));sys.exit(1)
if __name__=='__main__':main()
