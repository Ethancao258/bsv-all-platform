"""Use actual identity core guard, not client roles. Mount after grant registration."""
from .hr_doc_bridge import HRFailure

def build_authorizer(require, person_for_subject):
    def authorize(db, subject, tenant, store, participant, action):
        person=person_for_subject(db,subject)
        if not person or person.status!='active' or person.tr_code!=participant['person_id']:
            raise HRFailure('PERSON_NOT_AUTHORIZED',403)
        role=participant['role']
        if role=='candidate' and action in {'read','answer'}:return
        if role=='responsible' and action in {'read','answer','cancel'}:
            grant='hr.contract.manage'
        elif role=='witness' and action in {'read','answer'}:
            grant='hr.contract.witness'
        else:raise HRFailure('ACTION_FORBIDDEN',403)
        try:require(db,subject,grant,tenant,store)
        except Exception as e:
            if getattr(e,'status',None)==403:raise HRFailure('ACTION_FORBIDDEN',403) from None
            raise
    return authorize
