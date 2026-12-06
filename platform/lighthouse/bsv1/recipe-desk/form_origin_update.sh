#!/usr/bin/env bash
set -euo pipefail
umask 077
[[ "$(id -u)" == 0 ]] || exit 1
exec 9>/run/lock/bsv-recipe-desk.lock
flock -n 9
HERE="$(cd "$(dirname "$0")" && pwd)"
DST=/opt/bsv-recipe-desk
PY=/opt/bsv-all-internal-stage/current/identity/bin/python
UNIT=bsv-recipe-desk.service
systemctl is-active --quiet "$UNIT"
test -f /etc/systemd/system/$UNIT.d/90-form-auth.conf
test "$(git hash-object "$DST/form_app.py")" = "8a26259e44799f5b85acfb37618e410a5fb8db41" || { echo FORM_SOURCE_BASELINE_DIFFERS; exit 1; }
STAGE="$(mktemp -d /opt/bsv-recipe-origin.XXXXXX)"
chmod 755 "$STAGE"
for f in form_app.py form_test.py form_smoke.py; do install -m 644 "$HERE/$f" "$STAGE/$f"; done
install -m 644 "$DST/recipe_desk.py" "$STAGE/"
"$PY" -m py_compile "$STAGE/"*.py
"$PY" "$STAGE/form_test.py"
BACK="$(mktemp -d /opt/bsv-recipe-origin-backup.XXXXXX)"
for f in form_app.py form_smoke.py; do cp -p "$DST/$f" "$BACK/$f"; done
rollback(){
  for f in form_app.py form_smoke.py; do install -m 644 "$BACK/$f" "$DST/$f"; done
  systemctl restart "$UNIT"
  echo FORM_ORIGIN_CODE_ROLLED_BACK
}
trap 'rollback' ERR
for f in form_app.py form_smoke.py; do install -m 644 "$STAGE/$f" "$DST/$f"; done
systemctl restart "$UNIT"
"$PY" "$DST/form_smoke.py"
trap - ERR
echo FORM_BROWSER_SOURCE_POLICY_DEPLOYED_HTTP_SMOKE_OK
echo 'Open a fresh browser page at https://admin.bsvm.cn/recipes/ and test real form submission.'
