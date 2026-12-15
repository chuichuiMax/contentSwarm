#!/usr/bin/env python3
"""See why web-dev stays down after the entry files were restored."""
from __future__ import annotations

import os

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"

client = paramiko.SSHClient()
client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
client.connect(HOST, username="root", password=PASSWORD, timeout=20)
cmd = r"""
docker ps -a --filter name=web-dev --format '{{.Status}}'
echo '--- grep ---'
grep -c -E 'GHOST_OK|_lilith|FORCE_S0_OK' /srv/contentswarm/web/src/main.js /srv/contentswarm/web/vite.config.js || true
echo '--- logs ---'
docker logs web-dev --tail 80 2>&1
echo '--- vite ---'
curl -sS -m 5 -o /dev/null -w 'vite:%{http_code}\n' http://127.0.0.1:5173/ || true
"""
_, stdout, stderr = client.exec_command(cmd, timeout=30)
text = stdout.read().decode("utf-8", "replace")
err = stderr.read().decode("utf-8", "replace")
print(text.encode("ascii", "replace").decode())
if err.strip():
    print(err[-400:].encode("ascii", "replace").decode())
client.close()
