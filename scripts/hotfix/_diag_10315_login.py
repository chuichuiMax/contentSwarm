#!/usr/bin/env python3
"""Diagnose test env login: API health, 8080 /api proxy, login endpoint."""
from __future__ import annotations

import os

import paramiko

HOST = "172.16.103.15"
PWD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"

CMD = r"""
set +e
echo '=== docker ==='
docker ps --format 'table {{.Names}}\t{{.Status}}' | head -8
echo '=== health direct 5050 ==='
curl -sS -m 8 -w '\nhttp_code=%{http_code}\n' http://127.0.0.1:5050/api/system/health | tail -3
echo '=== health via 8080 ==='
curl -sS -m 8 -w '\nhttp_code=%{http_code}\n' http://127.0.0.1:8080/api/system/health | tail -3
echo '=== login probe (bad creds) ==='
curl -sS -m 15 -w '\nhttp_code=%{http_code} time=%{time_total}\n' \
  -H 'Content-Type: application/json' \
  -d '{"username":"__diag__","password":"__diag__"}' \
  http://127.0.0.1:8080/api/auth/login | tail -5
echo '=== api-dev logs tail ==='
docker logs api-dev --tail 25 2>&1
echo '=== nginx 8080 listen ==='
nginx -T 2>/dev/null | grep -n 'listen 8080' | head -5
"""


def main() -> int:
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=PWD, timeout=30)
    try:
        _, o, e = c.exec_command(CMD, timeout=120)
        print(o.read().decode("utf-8", errors="replace"))
        err = e.read().decode("utf-8", errors="replace")
        if err.strip():
            print("[stderr]", err)
    finally:
        c.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())