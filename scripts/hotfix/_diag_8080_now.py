#!/usr/bin/env python3
"""Check why the public test site is not responding."""
from __future__ import annotations

import os

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
REMOTE = r"""
echo '---local---'
curl -sS -m 8 -o /dev/null -w 'root:%{http_code} time:%{time_total}\n' http://127.0.0.1:8080/ || echo root_fail
curl -sS -m 8 -o /dev/null -w 'health:%{http_code} time:%{time_total}\n' http://127.0.0.1:5050/api/system/health || echo health_fail
curl -sS -m 8 -o /dev/null -w 'vite:%{http_code} time:%{time_total}\n' http://127.0.0.1:5173/ || echo vite_fail
echo '---docker---'
docker ps --format '{{.Names}} {{.Status}}' | grep -E 'api-dev|web-dev|nginx' || true
echo '---nginx err---'
tail -n 20 /var/log/nginx/error.log
echo '---api---'
docker logs api-dev --tail 25
"""

client = paramiko.SSHClient()
client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
client.connect(HOST, username="root", password=PASSWORD, timeout=20)
_, stdout, stderr = client.exec_command(REMOTE, timeout=40)
print(stdout.read().decode("utf-8", "replace").encode("ascii", "replace").decode())
err = stderr.read().decode("utf-8", "replace")
if err.strip():
    print(err[-800:].encode("ascii", "replace").decode())
client.close()
