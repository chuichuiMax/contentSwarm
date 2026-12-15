#!/usr/bin/env python3
"""Confirm the sweep write route and the three stored rows."""
from __future__ import annotations

import os

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
REMOTE = r"""
curl -sS -m 8 -o /dev/null -w 'health:%{http_code}\n' http://127.0.0.1:5050/api/system/health
curl -sS -m 8 -o /dev/null -w 'put:%{http_code}\n' -X PUT http://127.0.0.1:8080/api/mp/admin-platform/bundle
curl -sS -m 8 http://127.0.0.1:8080/src/utils/adminPlatformBundleSync.js | grep -c dropBlankIdDuplicates
docker exec postgres psql -U postgres -d yuxi -t -A -c "SELECT payload::text FROM admin_platform_bundles WHERE id='global';" > /tmp/bundle.json
python3 - <<'PY'
import json
rows=json.loads(open('/tmp/bundle.json',encoding='utf-8').read()).get('buildingSweeps') or []
print('count', len(rows))
for row in rows:
    print(json.dumps({'id': row.get('id'), 'doorNo': row.get('doorNo'), 'customerName': row.get('customerName')}, ensure_ascii=True))
PY
"""

client = paramiko.SSHClient()
client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
client.connect(HOST, username="root", password=PASSWORD, timeout=20)
_, stdout, stderr = client.exec_command(REMOTE, timeout=30)
print(stdout.read().decode("utf-8", "replace").encode("ascii", "replace").decode())
err = stderr.read().decode("utf-8", "replace")
if err.strip():
    print(err[-400:].encode("ascii", "replace").decode())
client.close()
