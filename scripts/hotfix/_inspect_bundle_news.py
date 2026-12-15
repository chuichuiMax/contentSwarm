#!/usr/bin/env python3
"""Search the test database for 岭南 sweep-like rows."""
from __future__ import annotations

import os

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"

REMOTE = r"""
python3 - <<'PY'
import json
raw=open('/tmp/bundle.json',encoding='utf-8').read().strip()
data=json.loads(raw)
news=data.get('buildingNews') or []
print('NEWS')
for row in news:
    print(json.dumps(row, ensure_ascii=False)[:300])
print('GALLERIES')
for row in data.get('unitGalleries') or []:
    print(json.dumps(row, ensure_ascii=False)[:300])
PY
docker exec postgres psql -U postgres -d yuxi -c "\dt" 
"""

client = paramiko.SSHClient()
client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
client.connect(HOST, username="root", password=PASSWORD, timeout=20)
_, stdout, stderr = client.exec_command(REMOTE, timeout=40)
print(stdout.read().decode("utf-8", "replace").encode("ascii", "replace").decode())
err = stderr.read().decode("utf-8", "replace")
if err.strip():
    print(err[-400:].encode("ascii", "replace").decode())
client.close()
