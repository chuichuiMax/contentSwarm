#!/usr/bin/env python3
"""Print bundle datasets with ASCII escapes so the record shape is visible."""
from __future__ import annotations

import os

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
REMOTE = r"""
python3 - <<'PY'
import json
data=json.loads(open('/tmp/bundle.json',encoding='utf-8').read())
for key in ('buildingNews','unitGalleries','unitGalleryImages','wikiFiles'):
    rows=data.get(key) or []
    print('====', key, len(rows))
    for row in rows:
        if isinstance(row, dict):
            brief={k: row.get(k) for k in list(row)[:12]}
            print(json.dumps(brief, ensure_ascii=True)[:400])
        else:
            print(type(row).__name__)
print('media_keys', list((data.get('buildingNewsMedia') or {}).keys()))
PY
"""

client = paramiko.SSHClient()
client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
client.connect(HOST, username="root", password=PASSWORD, timeout=20)
_, stdout, stderr = client.exec_command(REMOTE, timeout=30)
print(stdout.read().decode("utf-8", "replace"))
err = stderr.read().decode("utf-8", "replace")
if err.strip():
    print(err[-200:])
client.close()
