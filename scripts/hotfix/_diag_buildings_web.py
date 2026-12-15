#!/usr/bin/env python3
from __future__ import annotations

import os

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
CMD = r"""
echo '=== web log ==='
docker logs web-dev --tail 60 2>&1 | tail -60
echo '=== nginx err ==='
tail -n 30 /var/log/nginx/error.log 2>/dev/null || true
echo '=== module ==='
curl -sS -m 20 -o /tmp/bm.out -w 'view %{http_code} %{time_total} %{size_download}\n' http://127.0.0.1:8080/src/views/admin/BuildingManageView.vue || echo view_fail
echo '=== index assets ==='
python3 - <<'PY'
import urllib.request
html = urllib.request.urlopen('http://127.0.0.1:8080/admin-platform/buildings', timeout=15).read().decode('utf-8','replace')
print(html[:800])
PY
"""


def main() -> None:
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(HOST, username="root", password=PASSWORD, timeout=20)
    _, stdout, stderr = client.exec_command(CMD, timeout=40)
    print(stdout.read().decode("utf-8", "replace"))
    err = stderr.read().decode("utf-8", "replace")
    if err.strip():
        print(err[-600:])
    client.close()


if __name__ == "__main__":
    main()
