#!/usr/bin/env python3
from __future__ import annotations

import os

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
CMD = r"""
echo '=== df ==='
df -h /
echo '=== ps ==='
docker ps --format '{{.Names}} {{.Status}}' 
echo '=== health ==='
curl -sS -m 8 -o /tmp/health.out -w 'health %{http_code} %{time_total}\n' http://127.0.0.1:5050/api/system/health || echo health_fail
head -c 200 /tmp/health.out; echo
echo '=== page ==='
curl -sS -m 12 -o /dev/null -w 'page8080 %{http_code} %{time_total} %{size_download}\n' http://127.0.0.1:8080/admin-platform/buildings || echo page_fail
echo '=== api noauth ==='
curl -sS -m 12 -o /tmp/est.out -w 'api %{http_code} %{time_total}\n' http://127.0.0.1:5050/api/estate-buildings || echo api_fail
head -c 300 /tmp/est.out; echo
echo '=== api log ==='
docker logs api-dev --tail 40 2>&1 | tail -40
"""


def main() -> None:
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(HOST, username="root", password=PASSWORD, timeout=20)
    _, stdout, stderr = client.exec_command(CMD, timeout=50)
    print(stdout.read().decode("utf-8", "replace"))
    err = stderr.read().decode("utf-8", "replace")
    if err.strip():
        print(err[-800:])
    client.close()


if __name__ == "__main__":
    main()
