#!/usr/bin/env python3
"""Search test Postgres for the Lingnan building id."""
from __future__ import annotations

import os

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
REMOTE = r"""
docker exec postgres psql -U postgres -d yuxi -t -A -c "SELECT name, code FROM estate_buildings WHERE id='fede4cb1-ca9f-4fe1-88cf-fd926f667e9f';" 
python3 - <<'PY'
import json, pathlib
p=pathlib.Path('/tmp/bundle.json')
data=json.loads(p.read_text(encoding='utf-8'))
needle='fede4cb1'
text=json.dumps(data, ensure_ascii=False)
print('uuid_in_bundle', needle in text)
news=data.get('buildingNews') or []
for row in news:
    print('NEWS_KEYS', sorted(row.keys()))
    print('NEWS_BUILDING', row.get('buildingId'), row.get('estate'), row.get('buildingName'))
PY
"""

client = paramiko.SSHClient()
client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
client.connect(HOST, username="root", password=PASSWORD, timeout=20)
_, stdout, stderr = client.exec_command(REMOTE, timeout=30)
raw = stdout.read().decode("utf-8", "replace")
print(raw.encode("ascii", "replace").decode())
err = stderr.read().decode("utf-8", "replace")
if err.strip():
    print(err[-300:].encode("ascii", "replace").decode())
client.close()
