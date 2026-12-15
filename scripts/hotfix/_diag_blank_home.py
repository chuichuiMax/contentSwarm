#!/usr/bin/env python3
"""Find the module that leaves the public homepage blank."""
from __future__ import annotations

import os

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
REMOTE = r"""
echo '---app imports---'
curl -sS -m 10 'http://127.0.0.1:5173/src/App.vue' | head -n 40
echo
echo '---404s since 07:30---'
awk '$4 ~ /09\/Dec\/2026:07:(3|4)/ && $9==404' /var/log/nginx/access.log | tail -n 30
echo '---vite log---'
docker logs web-dev --tail 40
"""

client = paramiko.SSHClient()
client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
client.connect(HOST, username="root", password=PASSWORD, timeout=20)
_, stdout, stderr = client.exec_command(REMOTE, timeout=30)
print(stdout.read().decode("utf-8", "replace").encode("ascii", "replace").decode())
err = stderr.read().decode("utf-8", "replace")
if err.strip():
    print(err[-600:].encode("ascii", "replace").decode())
client.close()
