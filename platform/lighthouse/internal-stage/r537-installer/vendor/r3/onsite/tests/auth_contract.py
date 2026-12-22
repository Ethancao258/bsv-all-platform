"""Exercise the patched authorization function with synthetic dependencies only."""
import ast,hashlib,hmac,sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock
tree=ast.parse(Path(sys.argv[1]).read_text())
fn,=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='pos_authorize']
fn.decorator_list=[]
mod=ast.fix_missing_locations(ast.Module(body=[fn],type_ignores=[]))
token='a'*40
db=MagicMock();db.scalars.return_value=['legacy']
device=SimpleNamespace(legal_entity_id='L',store_id='BSVM',state='registered',token_digest=hashlib.sha256(token.encode()).hexdigest())
identity=MagicMock()
identity.require_integration_service.return_value=dict(actions=['pos.order.read'],legal_entities=['L'],academy_stores=['BSVM'])
identity.router.session.return_value.__enter__.return_value=db
identity.bearer_session.return_value=SimpleNamespace(subject='subject')
db.get.return_value=device
env=dict(isolated=lambda:None,identity=identity,LEGAL='L',BUSY_REASON={'STORE_UNAUTHORIZED':'denied','DEVICE_UNVERIFIED':'denied','POS_GRANT_REQUIRED':'denied'},
         available_stores=lambda:['BSVM'],person_for_subject=lambda *a:SimpleNamespace(tr_code='TRA0001'),
         now=lambda:None,active_employee=lambda *a:True,scoped_pos_action=lambda *a:True,
         shift_for_now=lambda *a:None,ROLE='bartender',Device=object(),LegacyAlias=SimpleNamespace(legacy_value=MagicMock(),legal_entity_id=MagicMock(),source_system=MagicMock(),tr_code=MagicMock()),
         select=lambda *a:MagicMock(),hashlib=hashlib,hmac=hmac)
exec(compile(mod,'patched-academy','exec',flags=__import__('__future__').annotations.compiler_flag),env)
check=env['pos_authorize'];body=SimpleNamespace(action='pos.order.read',store_id='BSVM',device_id='device',device_token=token)
result=check(body,None)
assert result['allowed'] and result['shift_id']=='POS_NO_ATTENDANCE_CONTEXT_V1'
env['active_employee']=lambda *a:False
assert not check(body,None)['allowed']
env['active_employee']=lambda *a:True;env['scoped_pos_action']=lambda *a:False
assert not check(body,None)['allowed']
env['scoped_pos_action']=lambda *a:True
device.state='revoked'
assert not check(body,None)['allowed']
device.state='registered';body.store_id='BSVS'
assert not check(body,None)['allowed']
print('PASS synthetic no-shift, active employment, scope, device revocation and store denial')
body.store_id='BSVM'
env['shift_for_now']=lambda *a:SimpleNamespace(shift_id='real-id',status='confirmed')
assert check(body,None)['shift_id']=='real-id'
