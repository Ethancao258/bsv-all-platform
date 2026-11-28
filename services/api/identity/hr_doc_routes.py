"""Existing FastAPI router. Only participant read and draft commands enabled."""
import hashlib
from typing import Literal
from uuid import UUID
from fastapi import APIRouter,Request,Query,Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel,ConfigDict,Field
from .hr_doc_bridge import HRFailure
class Command(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)
    operation_id:str=Field(min_length=36,max_length=36)
    expected_revision:int=Field(ge=0)
    action:Literal['answer','cancel']
    body:dict
def build_router(*,source_router,current_session,person_for_subject,repository,authorize):
    if not all(callable(x) for x in (current_session,person_for_subject,authorize)):raise RuntimeError('HR identity hooks required')
    api=APIRouter(prefix='/api/v1/hr-doc')
    def call(request,tenant,write,fn):
        try:
            with source_router.session(write=write) as db:
                sess=current_session(request,db,csrf=write)
                person=person_for_subject(db,sess.subject)
                if person is None or person.status!='active':raise HRFailure('PERSON_NOT_AUTHORIZED',403)
                ref=hashlib.sha256(request.cookies.get('bsv_identity_session','').encode()).hexdigest()
                return fn(db,person.tr_code,ref,sess.subject)
        except HRFailure as e:return JSONResponse({'code':e.code},status_code=e.status,headers={'Cache-Control':'no-store'})
    def _can_read(db,subject,tenant,row,tr):
        try:
            authorize(db,subject,tenant,row['store_code'],{'person_id':tr,'role':row['role'],'role_index':row['role_index']},'read')
            return True
        except HRFailure as e:
            if e.status in (403,404):return False
            raise
    @api.get('/packets')
    def list_packets(request:Request,response:Response,tenant_id:str=Query(min_length=1,max_length=80)):
        response.headers['Cache-Control']='no-store'
        return call(request,tenant_id,False,lambda db,tr,ref,subject:[row for row in repository.list_for_person(db,tenant_id,tr) if _can_read(db,subject,tenant_id,row,tr)])
    @api.get('/packets/{packet_id}')
    def get_packet(request:Request,response:Response,packet_id:UUID,tenant_id:str=Query(min_length=1,max_length=80)):
        def read(db,tr,ref,subject):
            row,s,p=repository.load(db,tenant_id,str(packet_id),tr)
            authorize(db,subject,tenant_id,row['store_code'],p,'read')
            tasks=[x for x in s['plan']['tasks'] if x['role']==p['role'] and x['role_index']==p['role_index']]
            return {'packet_id':s['packet_id'],'phase':s['phase'],'revision':s['revision'],'role':p['role'],'tasks':tasks,'decisions':{x['task_id']:s['decisions'][x['task_id']] for x in tasks if x['task_id'] in s['decisions']}}
        response.headers['Cache-Control']='no-store'
        return call(request,tenant_id,False,read)
    @api.post('/packets/{packet_id}/commands')
    def command(request:Request,response:Response,packet_id:UUID,body:Command,tenant_id:str=Query(min_length=1,max_length=80)):
        response.headers['Cache-Control']='no-store'
        return call(request,tenant_id,True,lambda db,tr,ref,subject:repository.execute(db,tenant_id,str(packet_id),tr,ref,body.model_dump(),authorize=authorize,subject=subject))
    return api
