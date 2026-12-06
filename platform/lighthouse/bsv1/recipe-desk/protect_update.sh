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
test "$(git hash-object "$DST/form_app.py")" = "174242f09750efeafafd90d22f3443d8e21128dd" || { echo FORM_BASELINE_DIFFERS; exit 1; }
STAGE="$(mktemp -d /opt/bsv-recipe-protect.XXXXXX)"
chmod 755 "$STAGE"
for f in recipe_desk.py form_app.py selftest.py form_smoke.py protect_migrate.py protect_verify.py; do install -m 644 "$HERE/$f" "$STAGE/$f"; done
# Preserve exact local auth function; only known baseline business code is accepted.
"$PY" -c 'import ast,sys;from pathlib import Path
a,b,c=map(Path,sys.argv[1:])
def nodes(p):
 s=p.read_text();t=ast.parse(s);n=next(x for x in t.body if isinstance(x,ast.FunctionDef) and x.name=="auth");t.body.remove(n);return s,n,ast.dump(t,include_attributes=False)
sa,na,aa=nodes(a);sb,nb,ab=nodes(b);assert aa==ab,"BUSINESS_BASELINE_DIFFERS"
sc,nc,_=nodes(c);la=sb.splitlines(keepends=True);lc=sc.splitlines(keepends=True);lc[nc.lineno-1:nc.end_lineno]=la[nb.lineno-1:nb.end_lineno];c.write_text("".join(lc))' "$HERE/recipe_desk.baseline" "$DST/recipe_desk.py" "$STAGE/recipe_desk.py"
"$PY" -m py_compile "$STAGE/"*.py
# Isolated business tests use canonical auth rather than server-local alias logic.
TESTDIR="$(mktemp -d /opt/bsv-recipe-tests.XXXXXX)"
chmod 755 "$TESTDIR"
install -m 644 "$HERE/recipe_desk.py" "$HERE/selftest.py" "$HERE/form_app.py" "$HERE/form_test.py" "$TESTDIR/"
"$PY" "$TESTDIR/selftest.py"
"$PY" "$TESTDIR/form_test.py"
runuser -u bsvint-postgres -- "$PY" "$STAGE/protect_migrate.py"
"$PY" "$STAGE/protect_verify.py"
BACK="$(mktemp -d /opt/bsv-recipe-protect-backup.XXXXXX)"
for f in recipe_desk.py form_app.py form_smoke.py; do cp -p "$DST/$f" "$BACK/$f"; done
rollback(){
  for f in recipe_desk.py form_app.py form_smoke.py; do install -m 644 "$BACK/$f" "$DST/$f"; done
  systemctl restart "$UNIT"
  echo RECIPE_PROTECTION_ROLLED_BACK_DATA_RETAINED
}
trap 'rollback' ERR
for f in recipe_desk.py form_app.py form_smoke.py; do install -m 644 "$STAGE/$f" "$DST/$f"; done
systemctl restart "$UNIT"
"$PY" "$DST/form_smoke.py"
trap - ERR
echo RECIPE_DATA_PROTECTION_LIVE_SMOKE_OK
echo 'Explicit draft save only; actual real draft and published version restart/backup verification required.'
