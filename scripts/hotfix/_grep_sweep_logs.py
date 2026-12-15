#!/usr/bin/env python3
"""Look through API logs for sweep writes."""
from __future__ import annotations

import os

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
REMOTE = r"""
docker logs api-dev --since 6h 2>&1 | grep -E 'sweep|admin-platform/bundle|扫楼' | tail -n 40
echo '---nginx---'
grep -E 'admin-platform/bundle' /var/log/nginx/access.log | tail -n 30
"""

client = paramiko.SSHClient()
client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
client.connect(HOST, username="root", password=PASSWORD, timeout=20)
_, stdout, stderr = client.exec_command(REMOTE, timeout=40)
print(stdout.read().decode("utf-8", "replace").encode("ascii", "replace").decode())
err = stderr.read().decode("utf-8", "replace")
if err.strip():
    print(err[-300:].encode("ascii", "replace").decode())
client.close()
