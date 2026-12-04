#!/usr/bin/env bash
set -euo pipefail
umask 077
[[ "$(id -u)" == 0 ]] || exit 1
exec 9>/run/lock/bsv-recipe-desk.lock
flock -n 9
HERE="$(cd "$(dirname "$0")" && pwd)"
DST=/opt/bsv-recipe-desk
PY=/opt/bsv-all-internal-stage/current/identity/bin/python
systemctl is-active --quiet bsv-recipe-desk
test -f "$DST/recipe_desk.py"
test -f /etc/bsv-recipe-desk/service.env
# Copy candidate into root-owned location readable by the actual service and DB OS users.
STAGE="$(mktemp -d /opt/bsv-recipe-hotfix.XXXXXX)"
chmod 755 "$STAGE"
for f in recipe_desk.py selftest.py smoke.py live_verify.py; do install -m 644 "$HERE/$f" "$STAGE/$f"; done
"$PY" -m py_compile "$STAGE/"*.py
"$PY" "$STAGE/selftest.py"
"$PY" "$STAGE/live_verify.py"
# Only now replace the running application; rollback if actual HTTPS acceptance fails.
BACK="$(mktemp -d /opt/bsv-recipe-rollback.XXXXXX)"
for f in recipe_desk.py selftest.py smoke.py; do cp -p "$DST/$f" "$BACK/$f"; done
rollback() {
  for f in recipe_desk.py selftest.py smoke.py; do install -m 644 "$BACK/$f" "$DST/$f"; done
  systemctl restart bsv-recipe-desk
  echo 'RECIPE_CODE_ROLLED_BACK; additive location column retained'
}
for f in recipe_desk.py selftest.py smoke.py; do install -m 644 "$STAGE/$f" "$DST/$f"; done
if ! systemctl restart bsv-recipe-desk || ! "$PY" "$DST/smoke.py"; then rollback; exit 1; fi
echo 'RECIPE_DESK_TONIGHT_READY_FOR_REAL_MANAGER_CONFIRMATION'
echo 'Staff: https://admin.bsvm.cn/recipes/'
echo 'Admin: https://admin.bsvm.cn/recipes/manage/'
echo 'Credentials retained in /etc/bsv-recipe-desk/credentials.json (do not print service.env)'
