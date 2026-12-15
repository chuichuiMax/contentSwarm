#!/usr/bin/env python3
from __future__ import annotations

import os

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
CMD = r"""
curl -sS -m 20 -o /tmp/plan.vue -w 'view %{http_code} %{time_total} %{size_download}\n' http://127.0.0.1:8080/src/views/admin/ProductSolutionView.vue
grep -c estateBuildingApi /tmp/plan.vue
grep -c BUILDING_SEED /tmp/plan.vue || true
"""


def main() -> None:
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(HOST, username="root", password=PASSWORD, timeout=20)
    _, stdout, stderr = client.exec_command(CMD, timeout=30)
    print(stdout.read().decode("utf-8", "replace"))
    err = stderr.read().decode("utf-8", "replace")
    if err.strip():
        print(err[-300:])
    client.close()


if __name__ == "__main__":
    main()
