#!/usr/bin/env python3
"""Find 中铁·岭南府 sweep rows in the test database."""
from __future__ import annotations

import os

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"

SQL = r"""
SELECT id, updated_at, length(payload::text)
FROM admin_platform_bundles;
"""

client = paramiko.SSHClient()
client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
client.connect(HOST, username="root", password=PASSWORD, timeout=20)
_, stdout, stderr = client.exec_command(
    "docker exec postgres psql -U postgres -d yuxi -c "
    "\"SELECT id, updated_at, octet_length(payload::text) FROM admin_platform_bundles;\" && "
    "docker exec postgres psql -U postgres -d yuxi -t -A -c "
    "\"SELECT payload::text FROM admin_platform_bundles WHERE id='global';\" > /tmp/bundle.json; "
    "python3 - <<'PY'\n"
    "import json\n"
    "raw=open('/tmp/bundle.json',encoding='utf-8').read().strip()\n"
    "print('bytes', len(raw))\n"
    "if not raw:\n"
    "    raise SystemExit(0)\n"
    "data=json.loads(raw)\n"
    "print('keys', sorted(data.keys()))\n"
    "for key, value in data.items():\n"
    "    if isinstance(value, list):\n"
    "        print('list', key, len(value))\n"
    "    elif isinstance(value, dict):\n"
    "        print('dict', key, len(value))\n"
    "    else:\n"
    "        print('other', key, type(value).__name__)\n"
    "text=json.dumps(data, ensure_ascii=False)\n"
    "print('has_lingnan', '岭南' in text)\n"
    "sweeps=data.get('buildingSweeps') or data.get('sweeps') or []\n"
    "print('sweep_count', len(sweeps) if isinstance(sweeps, list) else type(sweeps).__name__)\n"
    "if isinstance(sweeps, list):\n"
    "    for row in sweeps:\n"
    "        blob=json.dumps(row, ensure_ascii=False)\n"
    "        if '岭南' in blob or True:\n"
    "            print('SWEEP', blob[:500])\n"
    "PY",
    timeout=40,
)
print(stdout.read().decode("utf-8", "replace"))
err = stderr.read().decode("utf-8", "replace")
if err.strip():
    print(err[-800:].encode("ascii", "replace").decode())
client.close()
