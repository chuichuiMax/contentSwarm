#!/usr/bin/env python3
"""Time the homepage and its first script through public nginx."""
from __future__ import annotations

import os
import re

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
REMOTE = r"""
html=$(curl -sS -m 15 -w '\nTIME:%{time_total} CODE:%{http_code} SIZE:%{size_download}\n' http://127.0.0.1:8080/)
echo "$html" | tail -n 5
src=$(printf '%s' "$html" | python3 -c "import sys,re; t=sys.stdin.read(); m=re.search(r'src=\"([^\"]+)\"', t); print(m.group(1) if m else '')")
echo "SRC $src"
if [ -n "$src" ]; then
  curl -sS -m 20 -o /dev/null -w "script:%{http_code} time:%{time_total} size:%{size_download}\n" "http://127.0.0.1:8080$src" || echo script_fail
fi
echo '---slow access---'
awk '$NF+0 > 3 || $(NF-1)+0 > 3' /var/log/nginx/access.log | tail -n 15
echo '---disk---'
df -h / | tail -n 1
echo '---vite---'
ps -eo pid,etime,pcpu,pmem,cmd | awk '/vite/ && !/awk/'
"""

client = paramiko.SSHClient()
client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
client.connect(HOST, username="root", password=PASSWORD, timeout=20)
_, stdout, stderr = client.exec_command(REMOTE, timeout=50)
print(stdout.read().decode("utf-8", "replace").encode("ascii", "replace").decode())
err = stderr.read().decode("utf-8", "replace")
if err.strip():
    print(err[-500:].encode("ascii", "replace").decode())
client.close()
