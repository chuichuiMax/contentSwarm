#!/usr/bin/env python3
"""Locate the export-helper import and the Vite transform error."""
from __future__ import annotations

import os

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
REMOTE = r"""
curl -sS -m 15 -o /tmp/app.vue.js 'http://127.0.0.1:5173/src/App.vue'
echo "app_bytes $(wc -c < /tmp/app.vue.js)"
grep -n 'export-helper\|__x00__' /tmp/app.vue.js | head
echo '---error context---'
docker logs web-dev --tail 80 2>&1 | grep -n -E 'error|Error|failed|export-helper' | tail -n 30
"""

client = paramiko.SSHClient()
client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
client.connect(HOST, username="root", password=PASSWORD, timeout=20)
_, stdout, stderr = client.exec_command(REMOTE, timeout=30)
print(stdout.read().decode("utf-8", "replace").encode("ascii", "replace").decode())
err = stderr.read().decode("utf-8", "replace")
if err.strip():
    print(err[-800:].encode("ascii", "replace").decode())
client.close()
