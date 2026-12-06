#!/usr/bin/env bash
set -euo pipefail
umask 077
export PAGER=cat GIT_PAGER=cat PSQL_PAGER=cat
[[ "$(id -u)" == 0 ]] || exit 1
exec 9>/run/lock/bsv-recipe-desk.lock
flock -n 9
HERE="$(cd "$(dirname "$0")" && pwd)"
DST=/opt/bsv-recipe-desk
PY=/opt/bsv-all-internal-stage/current/identity/bin/python
UNIT=bsv-recipe-desk.service
DROP=/etc/systemd/system/$UNIT.d/90-form-auth.conf
systemctl is-active --quiet "$UNIT"
test -f "$DST/recipe_desk.py"
test -f /etc/bsv-staff1-credentials.json
# No overwrite of local business source, including the staff1 hotfix.
# Require identical known business handler except the legacy auth function.
"$PY" - "$HERE/recipe_desk.py" "$DST/recipe_desk.py" <<'PY'
import ast,sys
from pathlib import Path
def business(path):
    tree=ast.parse(Path(path).read_text())
    tree.body=[node for node in tree.body if not (isinstance(node,ast.FunctionDef) and node.name=="auth")]
    return ast.dump(tree,include_attributes=False)
if business(sys.argv[1])!=business(sys.argv[2]):
    raise SystemExit("BUSINESS_SOURCE_DIFFERS: preserve live files; return non-secret diff of business source")
print("BUSINESS_BASELINE_MATCH")
PY
[[ ! -e "$DROP" ]] || { echo 'FORM_ALREADY_INSTALLED_OR_CONFIG_EXISTS'; exit 1; }
STAGE="$(mktemp -d /opt/bsv-recipe-form.XXXXXX)"
chmod 755 "$STAGE"
for f in form_app.py form_prepare.py form_smoke.py form_test.py recipe_desk.py; do install -m 644 "$HERE/$f" "$STAGE/$f"; done
# Validate against the actual business handler rather than replacing it.
cp "$DST/recipe_desk.py" "$STAGE/recipe_desk.py"
"$PY" -m py_compile "$STAGE/"*.py
"$PY" "$STAGE/form_test.py"
"$PY" "$STAGE/form_prepare.py"
install -m 644 "$HERE/form_app.py" "$HERE/form_smoke.py" "$DST/"
install -d -m 755 "$(dirname "$DROP")"
cat >"$DROP" <<EOF
[Service]
EnvironmentFile=/etc/bsv-recipe-desk/form.env
StateDirectory=bsv-recipe-desk
StateDirectoryMode=0700
UMask=0077
ExecStart=
ExecStart=$PY $DST/form_app.py
EOF
rollback(){
  rm -f "$DROP"
  systemctl daemon-reload
  systemctl restart "$UNIT"
  echo FORM_CODE_ROLLED_BACK_EXISTING_BUSINESS_AND_CREDENTIALS_RETAINED
}
systemctl daemon-reload
if ! systemctl restart "$UNIT" || ! "$PY" "$DST/form_smoke.py"; then rollback; exit 1; fi
echo FORM_LOGIN_LIVE_CANDIDATE_REAL_MANAGER_PUBLISH_PENDING
echo 'Staff: https://admin.bsvm.cn/recipes/'
echo 'Admin: https://admin.bsvm.cn/recipes/manage/'
echo 'Staff1 password unchanged. New recipe reviewer1 password is in /etc/bsv-recipe-desk/form-admin.json (private terminal only).'
