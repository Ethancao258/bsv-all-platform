"""Staff knowledge permission must not imply POS authority."""
from .conftest import create_person,onboard,grant_action,admin_post
from services.api.identity.api import router
from sqlalchemy import select
from domains.workforce.identity.models import AuthLink
from domains.workforce.identity.core import has_action

def test_store_knowledge_without_pos_and_revocation():
    user,one,two,tr,_=create_person("knowledge-reader")
    onboard(tr,one,two)
    with router.session() as db:
        subject=db.scalar(select(AuthLink.auth_subject_id).where(AuthLink.tr_code==tr, AuthLink.revoked_at.is_(None)))
        assert subject
    action="store.knowledge.read"
    with router.session() as db:
        assert not has_action(db,subject,action,"BSVT","DEMO_LEGAL")
    gid=grant_action(tr,one,two,action,store="BSVT")
    with router.session() as db:
        assert has_action(db,subject,action,"BSVT","DEMO_LEGAL")
        assert not has_action(db,subject,action,"BSVM","DEMO_LEGAL")
        assert not has_action(db,subject,action,None,"DEMO_LEGAL")
        assert not has_action(db,subject,action,"BSVT","OTHER_LEGAL")
        assert not has_action(db,subject,"pos.order.create","BSVT","DEMO_LEGAL")
        assert not has_action(db,subject,"hq.catalog.confidential",None,"DEMO_LEGAL")
    result=admin_post(one,f"/api/v1/identity/grants/{gid}/revoke",{"legal_entity_id":"DEMO_LEGAL","reason":"Revoke synthetic knowledge access"})
    assert result.status_code==200
    with router.session() as db:
        assert not has_action(db,subject,action,"BSVT","DEMO_LEGAL")
