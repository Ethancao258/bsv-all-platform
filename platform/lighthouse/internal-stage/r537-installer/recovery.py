"""Durable recovery for interrupted local deployment; never restore order DB."""
import json, os
from pathlib import Path
import engine as e

def record(path, data):
    e.atomic(path, (json.dumps(data,sort_keys=True)+'\n').encode(),0o600)

def recover_policy():
    pending = []
    for repo in sorted(e.STATE.glob('r536-approval-*')):
        marker=repo/'pending.json'
        if marker.exists():pending.append(str(marker))
    e.need(not pending,'pending legacy policy transaction; manual reconciliation required')

def recover_transaction(live):
    for marker in sorted(e.STATE.glob('r536-*/backup/pending.json')):
        backup=marker.parent
        j=json.loads(e.trusted(marker,True))
        e.need(j['live']==str(live),'recovery release changed')
        e.idle()
        e.validate_restore(live,backup)
        if e.state(e.TIMER)=='active':e.run('systemctl','stop',e.TIMER)
        e.idle()
        for u in e.UNITS:e.run('systemctl','stop',u)
        e.need(all(e.state(u) in ('inactive','failed') for u in e.UNITS),'service still running')
        e.need(e.dbcheck()['open_visits']==0,'open visits; manual recovery required')
        e.restore(live,backup)
        for u in reversed(e.UNITS):
            if j['units'][u]=='active':e.run('systemctl','start',u)
        e.health()
        if j['timer']=='active':e.run('systemctl','start',e.TIMER)
        marker.unlink()
        print('INTERRUPTED_TRANSACTION_RECOVERED',str(backup),flush=True)
