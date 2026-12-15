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
        "curl -sS -m 8 -o /dev/null -w 'health %{http_code}\\n' http://127.0.0.1:5050/api/system/health; "
        "docker logs api-dev --tail 15 2>&1 | tail -15",
        timeout=20,
    )
    print(stdout.read().decode("utf-8", "replace"))
    client.close()


if __name__ == "__main__":
    main()
