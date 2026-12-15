#!/usr/bin/env python3
"""Show recent public homepage requests from the test nginx log."""
from __future__ import annotations

import os

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
REMOTE = r"""
echo '---recent root---'
grep 'GET / HTTP' /var/log/nginx/access.log | tail -n 20
echo '---client---'
grep '220.168.34.198' /var/log/nginx/access.log | tail -n 15
echo '---listen---'
ss -lnt | awk '$4 ~ /:8080|:5173|:5050/'
"""

client = paramiko.SSHClient()
client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
client.connect(HOST, username="root", password=PASSWORD, timeout=20)
_, stdout, stderr = client.exec_command(REMOTE, timeout=20)
print(stdout.read().decode("utf-8", "replace").encode("ascii", "replace").decode())
err = stderr.read().decode("utf-8", "replace")
if err.strip():
    print(err[-300:].encode("ascii", "replace").decode())
client.close()
