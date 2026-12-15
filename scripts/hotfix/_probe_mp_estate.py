#!/usr/bin/env python3
"""Check whether the test host already serves the mini-program building list."""
from __future__ import annotations

import os

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"

client = paramiko.SSHClient()
client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
client.connect(HOST, username="root", password=PASSWORD, timeout=20)
_, stdout, stderr = client.exec_command(
    "grep -n estate-buildings /srv/contentswarm/backend/server/routers/mp_router.py || echo 'mp_router: missing'; "
    "test -f /srv/contentswarm/backend/package/yuxi/services/estate_building_service.py && echo service:yes || echo service:no; "
    "test -f /srv/contentswarm/backend/package/yuxi/repositories/estate_building_repository.py && echo repo:yes || echo repo:no; "
    "curl -sS -m 8 -o /dev/null -w 'mp:%{http_code}\\n' http://127.0.0.1:5050/api/mp/estate-buildings || true; "
    "curl -sS -m 8 -o /dev/null -w 'pc:%{http_code}\\n' http://127.0.0.1:5050/api/estate-buildings || true; "
    "wc -c /srv/contentswarm/backend/server/routers/mp_router.py "
    "/srv/contentswarm/backend/package/yuxi/services/estate_building_service.py "
    "/srv/contentswarm/backend/package/yuxi/services/mp_service.py "
    "/srv/contentswarm/backend/package/yuxi/services/requirement_list_service.py "
    "/srv/contentswarm/backend/package/yuxi/storage/postgres/models_content.py",
    timeout=30,
)
print(stdout.read().decode("utf-8", "replace").encode("ascii", "replace").decode())
err = stderr.read().decode("utf-8", "replace")
if err.strip():
    print(err[-400:].encode("ascii", "replace").decode())
client.close()
