"""Local-only real Chromium exercise with a temporary SQLite DB and synthetic map fixtures."""
import argparse
import hashlib
import json
import os
import secrets
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from playwright.sync_api import sync_playwright
from run_vendor_suite import synthesize_maps

ROOT=Path(__file__).resolve().parents[2]

def free_port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0));return sock.getsockname()[1]

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--baseline-src',required=True,type=Path);args=parser.parse_args()
    baseline=args.baseline_src.resolve(strict=True);port=free_port()
    with tempfile.TemporaryDirectory(prefix='r537-browser-local-') as temp:
        root=Path(temp)/'src';shutil.copytree(baseline,root)
        shutil.copy2(ROOT/'services/api/bsv1/app.py',root/'services/api/bsv1/app.py')
        shutil.copy2(ROOT/'apps/store-console/bsv1/app.js',root/'apps/store-console/bsv1/app.js')
        client_js=root/'apps/store-console/bsv1/app.js';client_text=client_js.read_text();client_js.write_text(client_text.replace("$('modalResult').textContent=error.message;","$('modalResult').textContent=error.message+'\\n'+(error.stack||'');"))
        pos=root/'services/api/bsv1';synthesize_maps(pos)
        sys.path.insert(0,str(pos));import bsv_layouts
        hashes={code:bsv_layouts.load_layout(code)[1] for code in ('BSVM','BSVS','BSVT')}
        app_path=pos/'app.py';source=app_path.read_text()
        for old,code in [('dc2464539ace91ca7d15c1f014ee5460da857185d8b2d6742366044c8280d8ec','BSVM'),('cb28842bc7280cdfb41949d2fa7560050fcd521ef49be74ba3d2e854d8c1101a','BSVS'),('6596ef114342704f259281597280fb4bd340ca302283d5972817bcc54936f786','BSVT')]:source=source.replace(old,hashes[code])
        app_path.write_text(source)
        dbpath=Path(temp)/'pos.sqlite3'
        env=dict(os.environ,BSV_MODE='local',BSV_APP_ENV='isolated',BSV_CATALOG_READ_SOURCE='postgres',BSV_DB_URL='postgresql://localhost/r537_fixture',BSV_PORT=str(port),BSV_DB_PATH=str(dbpath),PYTHONDONTWRITEBYTECODE='1')
        setup='''import os,sys,secrets\nsys.path.insert(0,sys.argv[1])\nimport app\napp.init_db()\nsalt=secrets.token_bytes(16)\nwith app.tx() as db:\n db.execute("insert into staff(id,staff_code,pin_salt,pin_digest,role,enabled) values(?,?,?,?,?,1)",(\'TEST-R537\',\'R537-BROWSER\',salt.hex(),app.pin_hash(sys.argv[2],salt),\'STAFF\'))\n db.execute("insert into staff_store_access(staff_id,store_id) values(?,?)",(\'TEST-R537\',\'BSVM\'))\n db.execute("update seat_cleaning set state=\'DIRTY\',dirty_at=\'2024-01-01T00:00:00+00:00\' where seat_id=\'BSVM-SEAT-0001\'")\n db.execute("update bathrooms set monitor_started_at=\'2024-01-01T00:00:00+00:00\' where store_id=\'BSVM\'")\n'''
        pin=f'{secrets.randbelow(10**8):08d}'
        subprocess.run([sys.executable,'-B','-c',setup,str(pos),pin],env=env,check=True,cwd=root)
        process=subprocess.Popen([sys.executable,'-B',str(app_path)],env=env,cwd=root,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
        try:
            import urllib.request
            for _ in range(80):
                try:
                    with urllib.request.urlopen(f'http://127.0.0.1:{port}/api/health',timeout=.5):break
                except Exception:time.sleep(.1)
            else:raise RuntimeError('local test server did not start')
            with sync_playwright() as pw:
                browser=pw.chromium.launch(headless=True,executable_path='/usr/bin/chromium',args=['--no-sandbox'])
                page=browser.new_page(viewport={'width':1280,'height':900})
                errors=[];responses=[];page.on('pageerror',lambda exc:errors.append(str(exc)));page.on('response',lambda res:responses.append((res.status,res.url)) if res.status>=400 and '/api/' in res.url else None)
                page.goto(f'http://127.0.0.1:{port}/',wait_until='domcontentloaded')
                page.locator('#loginDistrict').select_option('TEST_FIXTURE')
                page.locator('#loginStore').select_option('BSVM')
                page.locator('#staffCode').fill('R537-BROWSER');page.locator('#staffPin').fill(pin)
                page.locator('#loginForm button[type=submit]').click()
                page.locator('#modalConfirm').click();
                try:page.locator('#appPage').wait_for(state='visible',timeout=10000)
                except Exception:raise RuntimeError('login failed; error='+page.locator('#loginError').inner_text()+' modal='+page.locator('#modalResult').inner_text()+' js='+str(errors))
                overlay=page.locator('#criticalOverlay')
                def clear_attention():
                    for _ in range(8):
                        if overlay.is_visible():page.locator('#criticalGo').click()
                        if page.locator('#detailSheet').is_visible():page.locator('#detailDismiss').click()
                        if not overlay.is_visible() and not page.locator('#detailSheet').is_visible():break
                clear_attention()
                page.locator('[data-page="clean"]').click()
                dirty=page.locator('[data-cleanseat="BSVM-SEAT-0001"]');dirty.wait_for(state='visible')
                dirty.click();page.locator('#seatCheck').check();page.locator('#modalConfirm').click()
                page.locator('[data-cleanseat="BSVM-SEAT-0001"]').wait_for(state='detached',timeout=8000)
                row=sqlite3.connect(dbpath).execute("select state,cleaned_at from seat_cleaning where seat_id='BSVM-SEAT-0001'").fetchone()
                assert row and row[0]=='CLEAN' and row[1]
                page.wait_for_timeout(300)
                clear_attention()
                page.locator('[data-page="clean"]').click()
                bath=page.locator('[data-cleanbath="BSVM-RESTROOM-0001"]');bath.wait_for(state='visible');bath.click(timeout=5000)
                checks=page.locator('[data-bathcheck]');checks.nth(0).check();checks.nth(1).check();checks.nth(2).check()
                page.locator('#modalConfirm').click();assert '有清洁检查项未完成' in page.locator('#modalResult').inner_text()
                checks.nth(3).check()
                with page.expect_response(lambda response:'/api/housekeeping/clean-bathroom' in response.url and response.status==200,timeout=8000):
                    page.locator('#modalConfirm').click()
                bath_row=sqlite3.connect(dbpath).execute("select last_clean_at from bathrooms where id='BSVM-RESTROOM-0001'").fetchone()
                check_count=sqlite3.connect(dbpath).execute("select count(*) from bathroom_checks where bathroom_id='BSVM-RESTROOM-0001'").fetchone()[0]
                assert bath_row and bath_row[0] and check_count==1
                page.route('**/api/state',lambda route:route.abort() if getattr(route,'_r537_fail',False) else route.continue_())
                remaining={'n':2}
                def flaky(route):
                    if remaining['n']:
                        remaining['n']-=1;route.abort()
                    else:route.continue_()
                page.unroute('**/api/state');page.route('**/api/state',flaky)
                page.locator('#syncOffline').wait_for(state='visible',timeout=18000)
                page.locator('#offlineRetry').click();page.locator('#syncOffline').wait_for(state='hidden',timeout=10000)
                page.reload(wait_until='domcontentloaded')
                page.locator('#appPage').wait_for(state='visible',timeout=10000)
                assert not errors,errors
                print(json.dumps({'browser':'chromium','seat_state':row[0],'bathroom_check_count':check_count,'reconnect':'recovered','page_errors':errors,'synthetic_maps':True}))
                browser.close()
        finally:
            process.terminate()
            try:process.wait(timeout=5)
            except subprocess.TimeoutExpired:process.kill();process.wait()
            if process.stderr:
                err=process.stderr.read().decode(errors='replace')
                if process.returncode not in (0,-15):print('SERVER_STDERR',err[-2000:])

if __name__=='__main__':main()
