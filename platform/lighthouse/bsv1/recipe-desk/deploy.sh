#!/usr/bin/env bash
# Run from the downloaded directory; never change current/ or existing service units.
set -euo pipefail
umask 077
[[ "$(id -u)" == 0 ]] || { echo 'Run via sudo'; exit 1; }
exec 9>/run/lock/bsv-recipe-desk.lock
flock -n 9 || { echo 'Another recipe deployment is active'; exit 1; }
HERE="$(cd "$(dirname "$0")" && pwd)"
VENV="$(readlink -f /opt/bsv-all-internal-stage/current/identity)"
PY="$VENV/bin/python"
[[ -x "$PY" && "$VENV" == /opt/bsv-all-internal-stage/* ]] || { echo 'IDENTITY_VENV_UNAVAILABLE'; exit 1; }
"$PY" -c 'import psycopg; print("PSYCOPG_READY")'
# Do not reuse a port used by another service.
if ss -ltnH 'sport = :18769' | grep -q . && ! systemctl is-active --quiet bsv-recipe-desk.service; then echo 'PORT_CONFLICT'; exit 1; fi
install -d -m 755 /opt/bsv-recipe-desk
install -m 644 "$HERE/recipe_desk.py" "$HERE/provision.py" "$HERE/smoke.py" "$HERE/selftest.py" /opt/bsv-recipe-desk/
"$PY" -m py_compile /opt/bsv-recipe-desk/{recipe_desk,provision,smoke,selftest}.py "$HERE/nginx_route.py"
"$PY" /opt/bsv-recipe-desk/selftest.py
id bsv_recipe_desk >/dev/null 2>&1 || useradd --system --no-create-home --shell /usr/sbin/nologin bsv_recipe_desk
"$PY" /opt/bsv-recipe-desk/provision.py
cat >/etc/systemd/system/bsv-recipe-desk.service <<UNIT
[Unit]
Description=BSV operating recipe desk
After=network.target
[Service]
Type=simple
User=bsv_recipe_desk
Group=bsv_recipe_desk
WorkingDirectory=/opt/bsv-recipe-desk
EnvironmentFile=/etc/bsv-recipe-desk/service.env
ExecStart=$PY /opt/bsv-recipe-desk/recipe_desk.py
Restart=on-failure
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ProtectHome=true
[Install]
WantedBy=multi-user.target
UNIT
systemctl daemon-reload
systemctl enable bsv-recipe-desk.service >/dev/null
systemctl restart bsv-recipe-desk.service
for i in {1..12}; do
  if [[ "$(curl --silent --max-time 2 -o /dev/null -w '%{http_code}' http://127.0.0.1:18769/recipes/)" == 401 ]]; then break; fi
  sleep 1
done
[[ "$(curl --silent --max-time 2 -o /dev/null -w '%{http_code}' http://127.0.0.1:18769/recipes/)" == 401 ]] || { echo 'RECIPE_SERVICE_NOT_READY'; exit 1; }
# Only add the new exact URL prefix inside the existing admin HTTPS virtual host.
# Require a unique matching server block; never overwrite an entire vhost.
"$PY" "$HERE/nginx_route.py"
"$PY" /opt/bsv-recipe-desk/smoke.py
echo 'RECIPE_DESK_DEPLOYED'
echo 'Staff: https://admin.bsvm.cn/recipes/'
echo 'Admin: https://admin.bsvm.cn/recipes/manage/'
