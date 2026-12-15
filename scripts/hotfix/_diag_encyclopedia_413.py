#!/usr/bin/env python3
from __future__ import annotations

import os

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
CMD = r"""
echo '=== nginx 413 ==='
grep -n '413' /var/log/nginx/access.log | tail -n 20
echo '=== error ==='
grep -n 'encyclopedia\|client intended\|too large' /var/log/nginx/error.log | tail -n 20
echo '=== running limit ==='
nginx -T 2>/dev/null | grep -n 'client_max_body_size\|listen 8080' | head -40
echo '=== api log ==='
docker logs api-dev --tail 30 2>&1 | grep -E 'encyclopedia|413' | tail -20
"""


def main() -> None:
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(HOST, username="root", password=PASSWORD, timeout=20)
    _, stdout, stderr = client.exec_command(CMD, timeout=25)
    data = stdout.read().decode("utf-8", "replace")
    print(data.encode("ascii", "replace").decode())
    err = stderr.read().decode("utf-8", "replace")
    if err.strip():
        print(err[-400:].encode("ascii", "replace").decode())
    client.close()


if __name__ == "__main__":
    main()
