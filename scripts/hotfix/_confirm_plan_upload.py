#!/usr/bin/env python3
from __future__ import annotations

import os

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
REMOTE = r"""
curl -sS -m 12 -o /dev/null -w 'health:%{http_code} upload:%{http_code}\n' http://127.0.0.1:5050/api/system/health -o /dev/null -w 'health:%{http_code}\n' 
curl -sS -m 12 -o /dev/null -w 'upload:%{http_code}\n' -X POST http://127.0.0.1:8080/api/estate-buildings/admin-platform/plan-files
curl -sS -m 8 http://127.0.0.1:8080/src/views/admin/ProductSolutionView.vue | grep -c 'Word / Excel'
"""

client = paramiko.SSHClient()
client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
client.connect(HOST, username="root", password=PASSWORD, timeout=20)
_, stdout, stderr = client.exec_command(REMOTE, timeout=30)
print(stdout.read().decode("utf-8", "replace").encode("ascii", "replace").decode())
err = stderr.read().decode("utf-8", "replace")
if err.strip():
    print(err[-300:].encode("ascii", "replace").decode())
client.close()
