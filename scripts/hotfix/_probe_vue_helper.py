#!/usr/bin/env python3
"""Reproduce the Vue helper 404 that stops the homepage from booting."""
from __future__ import annotations

import os

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
REMOTE = r"""
echo '---helper via nginx---'
curl -sS -m 10 -D - -o /tmp/helper.body 'http://127.0.0.1:8080/@id/__x00__plugin-vue:export-helper' | head -n 15
echo '---body---'
head -c 200 /tmp/helper.body; echo
echo '---helper via vite---'
curl -sS -m 10 -o /dev/null -w 'vite:%{http_code} size:%{size_download}\n' 'http://127.0.0.1:5173/@id/__x00__plugin-vue:export-helper'
echo '---main---'
curl -sS -m 10 -o /dev/null -w 'main:%{http_code} time:%{time_total} size:%{size_download}\n' 'http://127.0.0.1:8080/src/main.js'
"""

client = paramiko.SSHClient()
client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
client.connect(HOST, username="root", password=PASSWORD, timeout=20)
_, stdout, stderr = client.exec_command(REMOTE, timeout=30)
print(stdout.read().decode("utf-8", "replace").encode("ascii", "replace").decode())
err = stderr.read().decode("utf-8", "replace")
if err.strip():
    print(err[-400:].encode("ascii", "replace").decode())
client.close()
