#!/usr/bin/env python3
from __future__ import annotations

import os

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"


def main() -> None:
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(HOST, username="root", password=PASSWORD, timeout=20)
    _, stdout, _ = client.exec_command(
        "grep -n 'MAX_FILE_BYTES\\|不能超过' /srv/contentswarm/backend/server/routers/encyclopedia_router.py; "
        "sleep 2; curl -sS -m 8 -o /dev/null -w 'health %{http_code}\\n' http://127.0.0.1:5050/api/system/health",
        timeout=20,
    )
    print(stdout.read().decode("utf-8", "replace").encode("ascii", "replace").decode())
    client.close()


if __name__ == "__main__":
    main()
