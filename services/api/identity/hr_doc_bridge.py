"""V2.7 bridge: existing Identity DB session, private Node reducer, encrypted state.
Not a complete provider or release publisher. Only answer/cancel are enabled.
"""
import base64, json, os, subprocess, threading
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy import text
MAX=4*1024*1024
class HRFailure(Exception):
    def __init__(self,code,status=409):
        self.code,self.status=code,status
        super().__init__(code)
class Engine:
    def __init__(self,root,worker,node='/usr/bin/node'):
        self.root=Path(root).resolve(strict=True)
        self.worker=Path(worker).resolve(strict=True)
        self.node=str(Path(node).resolve(strict=True))
        self.slots=threading.BoundedSemaphore(2)
    def call(self,op,**kw):
        data=json.dumps(dict(op=op,**kw),ensure_ascii=False,allow_nan=False,separators=(',',':')).encode()
        if len(data)>MAX:raise HRFailure('INPUT_TOO_LARGE',413)
        if not self.slots.acquire(timeout=1):raise HRFailure('ENGINE_BUSY',503)
        try:
            try:
                p=subprocess.run([self.node,str(self.worker),str(self.root)],input=data,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=5,check=True,env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8'},cwd=str(self.root))
                if len(p.stdout)>MAX:raise HRFailure('OUTPUT_TOO_LARGE',503)
                res=json.loads(p.stdout)
            except (OSError,subprocess.SubprocessError,ValueError):raise HRFailure('ENGINE_UNAVAILABLE',503) from None
            if res.get('ok') is not True:raise HRFailure(res.get('code','ENGINE_FAILURE'))
            return res['result']
        finally:self.slots.release()
class Cipher:
    def __init__(self,key_ref,get_key):
        if not key_ref or not callable(get_key):raise HRFailure('KMS_NOT_CONFIGURED',503)
        self.key_ref,self.get_key=key_ref,get_key
    def _aad(self,tenant,packet,purpose):
        return json.dumps([tenant,packet,purpose],separators=(',',':')).encode()
    def encrypt(self,obj,tenant,packet,purpose):
        nonce=os.urandom(12)
        data=json.dumps(obj,ensure_ascii=False,allow_nan=False,separators=(',',':')).encode()
        return nonce+AESGCM(self.get_key(self.key_ref)).encrypt(nonce,data,self._aad(tenant,packet,purpose))
    def decrypt(self,ciphertext,key_ref,tenant,packet,purpose):
        try:
            b=bytes(ciphertext)
            return json.loads(AESGCM(self.get_key(key_ref)).decrypt(b[:12],b[12:],self._aad(tenant,packet,purpose)))
        except Exception:raise HRFailure('STATE_INTEGRITY_FAILURE',503) from None
def utc_now():return datetime.now(timezone.utc).isoformat(timespec='milliseconds').replace('+00:00','Z')
def uid(value):
    try:return str(UUID(str(value)))
    except ValueError:raise HRFailure('INVALID_ID',422) from None
class Repository:
    def __init__(self,engine,cipher):self.engine,self.cipher=engine,cipher
    def _tenant(self,db,tenant):
        if db.get_bind().dialect.name!='postgresql':raise HRFailure('POSTGRES_REQUIRED',503)
        db.execute(text("SELECT set_config('bsv.hr_tenant', :tenant, true)"),{'tenant':tenant})
    def load(self,db,tenant,packet,person,*,lock=False):
        self._tenant(db,tenant);packet=uid(packet)
        q="""SELECT p.*,a.role,a.role_index FROM hr_doc.packet p JOIN hr_doc.participant a USING(tenant_id,packet_id)
        WHERE p.tenant_id=:t AND p.packet_id=CAST(:p AS uuid) AND a.person_id=:u"""
        if lock:q+=' FOR UPDATE OF p'
        row=db.execute(text(q),{'t':tenant,'p':packet,'u':person}).mappings().one_or_none()
        if row is None:raise HRFailure('PACKET_NOT_FOUND',404)
        s=self.cipher.decrypt(row['domain_state_ciphertext'],row['domain_key_ref'],tenant,packet,'state')
        if (s['packet_id'],s['tenant_id'],s['revision'],s['phase'])!=(packet,tenant,row['revision'],row['phase']):raise HRFailure('STATE_INTEGRITY_FAILURE',503)
        matches=[p for p in s['plan']['participants'] if p['person_id']==person and p['role']==row['role'] and p['role_index']==row['role_index']]
        if len(matches)!=1:raise HRFailure('PARTICIPANT_INTEGRITY_FAILURE',503)
        return row,s,matches[0]
    def list_for_person(self,db,tenant,person):
        self._tenant(db,tenant)
        rows=db.execute(text("""SELECT p.packet_id,p.store_code,p.phase,p.revision,p.updated_at,a.role,a.role_index FROM hr_doc.packet p JOIN hr_doc.participant a USING(tenant_id,packet_id) WHERE p.tenant_id=:t AND a.person_id=:u ORDER BY p.updated_at DESC LIMIT 100"""),{'t':tenant,'u':person}).mappings()
        return [dict(x) for x in rows]
    def execute(self,db,tenant,packet,person,session_ref,command,*,authorize,subject):
        if command.get('action') not in {'answer','cancel'}:raise HRFailure('COMMAND_NOT_ENABLED',503)
        if set(command)!={'operation_id','expected_revision','action','body'}:raise HRFailure('INVALID_COMMAND',422)
        command=dict(command,operation_id=uid(command['operation_id']))
        packet=uid(packet);row,s,participant=self.load(db,tenant,packet,person,lock=True)
        authorize(db,subject,tenant,row['store_code'],participant,command['action'])
        actor=dict(participant,tenant_id=tenant,authenticated=True,auth_session_id=session_ref)
        params={'t':tenant,'p':packet,'o':command['operation_id']}
        old=db.execute(text("""SELECT receipt FROM hr_doc.operation_receipt WHERE tenant_id=:t AND packet_id=CAST(:p AS uuid) AND operation_id=CAST(:o AS uuid)"""),params).scalar_one_or_none()
        result=self.engine.call('apply',state=s,command=command,context={'actor':actor,'now':utc_now()},receipt=old)
        if result['replay']:return result['receipt']
        n,e,receipt=result['state'],result['event'],result['receipt']
        enc=self.cipher.encrypt(n,tenant,packet,'state')
        enc_event=self.cipher.encrypt(e,tenant,packet,'event:'+str(e['sequence']))
        q="""UPDATE hr_doc.packet SET phase=:phase,revision=:rev,content_revision=:cr,domain_state_ciphertext=:ct,domain_key_ref=:key,updated_at=CAST(:now AS timestamptz) WHERE tenant_id=:t AND packet_id=CAST(:p AS uuid) AND revision=:prev"""
        res=db.execute(text(q),dict(params,phase=n['phase'],rev=n['revision'],cr=n['content_revision'],ct=enc,key=self.cipher.key_ref,now=n['updated_at'],prev=s['revision']))
        if res.rowcount!=1:raise HRFailure('REVISION_CONFLICT')
        body=json.dumps({'ciphertext_b64':base64.b64encode(enc_event).decode(),'key_ref':self.cipher.key_ref})
        db.execute(text("""INSERT INTO hr_doc.event(tenant_id,packet_id,sequence,operation_id,actor_person_id,role,role_index,server_at,previous_sha256,event_sha256,event_body) VALUES(:t,CAST(:p AS uuid),:seq,CAST(:o AS uuid),:person,:role,:idx,CAST(:at AS timestamptz),:prev,:hash,CAST(:body AS jsonb))"""),dict(params,seq=e['sequence'],person=person,role=participant['role'],idx=participant['role_index'],at=e['server_at'],prev=e['previous_sha256'],hash=e['event_sha256'],body=body))
        db.execute(text("""INSERT INTO hr_doc.operation_receipt(tenant_id,packet_id,operation_id,request_sha256,receipt) VALUES(:t,CAST(:p AS uuid),CAST(:o AS uuid),:hash,CAST(:body AS jsonb))"""),dict(params,hash=receipt['request_hash'],body=json.dumps(receipt)))
        return receipt
    def create(self,db,*,tenant,store,packet_id,facts,plan,expected,authorize_create):
        self._tenant(db,tenant);packet=uid(packet_id)
        authorize_create(db,tenant,store,plan['participants'],facts)
        release=db.execute(text("""SELECT release_sha256,status FROM hr_doc.release WHERE tenant_id=:t AND release_id=:r AND effective_from<=now() FOR SHARE"""),{'t':tenant,'r':plan['release_id']}).mappings().one_or_none()
        if not release or release['status']!='published' or release['release_sha256']!=plan['release_sha256']:raise HRFailure('RELEASE_NOT_PUBLISHED')
        s=self.engine.call('create_verified',input={'packet_id':packet,'tenant_id':tenant,'plan':plan,'facts':facts,'created_at':utc_now()},expected=expected)
        db.execute(text("""INSERT INTO hr_doc.packet(tenant_id,packet_id,store_code,release_id,phase,revision,content_revision,domain_state_ciphertext,domain_key_ref,created_at,updated_at) VALUES(:t,CAST(:p AS uuid),:store,:r,'DRAFT',0,0,:ct,:k,CAST(:at AS timestamptz),CAST(:at AS timestamptz))"""),{'t':tenant,'p':packet,'store':store,'r':plan['release_id'],'ct':self.cipher.encrypt(s,tenant,packet,'state'),'k':self.cipher.key_ref,'at':s['created_at']})
        for p in plan['participants']:
            db.execute(text("""INSERT INTO hr_doc.participant(tenant_id,packet_id,role,role_index,person_id) VALUES(:t,CAST(:p AS uuid),:role,:idx,:person)"""),{'t':tenant,'p':packet,'role':p['role'],'idx':p['role_index'],'person':p['person_id']})
        return {'packet_id':packet,'revision':0,'phase':'DRAFT'}
