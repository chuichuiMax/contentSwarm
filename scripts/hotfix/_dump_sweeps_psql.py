#!/usr/bin/env python3
"""Print sweep rows from the test database."""
from __future__ import annotations

import os

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
REMOTE = r"""
docker exec postgres psql -U postgres -d yuxi -t -A -c "SELECT payload::text FROM admin_platform_bundles WHERE id='global';" > /tmp/bundle.json
python3 - <<'PY'
import json
data=json.loads(open('/tmp/bundle.json',encoding='utf-8').read())
rows=data.get('buildingSweeps') or []
print('count', len(rows))
for row in rows:
    print(json.dumps({k: row.get(k) for k in ('id','buildingId','estate','customerName','layout','doorNo','area','decorStatus','situation','filler','filledAt')}, ensure_ascii=True))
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
