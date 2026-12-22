"""Verify an independently provisioned code-release authorization. Never create one."""
import contextlib,datetime,json,re
from pathlib import Path
import engine as e

@contextlib.contextmanager
def authorize(m, changes):
    request=e.SPEC["request"]
    hashes={k:e.sha(v) for k,v in changes.items()}
    target={**m["files"],**e.SPEC.get("registered_drift",{}),**hashes}
    e.need(hashes==e.SPEC["changed_files"] and e.digest(hashes)==request["changes_digest"] and e.digest(target)==request["target_digest"] and m["code_digest"]==request["base_digest"],"approval candidate mismatch")
    policy=json.loads(e.trusted(e.POL,True))
    grant=policy.get("code_release")
    e.need(isinstance(grant,dict) and grant.get("status")=="APPROVED_CODE_RELEASE", "independent code release approval required")
    e.need(grant.get("package_sha256")==e.os.environ.get('BSV_R537_PACKAGE_SHA256') and grant.get("base_digest")==request["base_digest"] and grant.get("target_digest")==request["target_digest"] and grant.get("changes_digest")==request["changes_digest"] and grant.get("scope")==request["scope"] and grant.get("git_sha")==request["git_sha"] and grant.get("legal_entity")=="BSV_ALL", "approval is not bound to this package and candidate")
    e.need(grant.get("approved_by") and grant.get("approval_ref") and grant.get("approval_ref")!=policy.get("approval_ref"), "independent approval evidence missing")
    try: expiry=datetime.datetime.fromisoformat(grant["expires_at"].replace("Z","+00:00"))
    except (KeyError,TypeError,ValueError,AttributeError): raise RuntimeError("approval expiry invalid")
    e.need(expiry.tzinfo is not None and expiry>datetime.datetime.now(datetime.timezone.utc),"approval expired")
    e.need(re.fullmatch("[0-9a-f]{40}",str(grant.get("git_sha"))) is not None,"approval Git SHA invalid")
    yield grant
