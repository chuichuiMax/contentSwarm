#!/usr/bin/env python3
"""Find mini-program sweep writes and where that client lives."""
from __future__ import annotations

import os

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
REMOTE = r"""
echo '--- wechat non-get ---'
awk '$0 ~ /wechatdevtools|MicroMessenger/ && $6 !~ /"GET/ {print}' /var/log/nginx/access.log | tail -n 30
echo '--- find mjs ---'
find /srv/contentswarm -name 'admin-platform-pc-bundle.mjs' -o -name '*sweep*' 2>/dev/null | head
"""

client = paramiko.SSHClient()
client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
client.connect(HOST, username="root", password=PASSWORD, timeout=20)
_, stdout, stderr = client.exec_command(REMOTE, timeout=25)
print(stdout.read().decode("utf-8", "replace").encode("ascii", "replace").decode())
err = stderr.read().decode("utf-8", "replace")
if err.strip():
    print(err[-300:].encode("ascii", "replace").decode())
client.close()
