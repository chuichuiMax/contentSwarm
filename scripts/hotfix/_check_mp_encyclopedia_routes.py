#!/usr/bin/env python3
"""Confirm the mini-program encyclopedia routes reloaded on the test host."""
from __future__ import annotations

import os

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"


def main() -> int:
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(HOST, username="root", password=PASSWORD, timeout=20)
    _, stdout, stderr = client.exec_command(
        "grep -n encyclopedia /srv/contentswarm/backend/server/routers/mp_router.py; "
        "echo '---'; "
        "curl -sS -m 8 -o /dev/null -w 'files:%{http_code}\\n' http://127.0.0.1:5050/api/mp/encyclopedia/files; "
        "curl -sS -m 8 -o /dev/null -w 'shares:%{http_code}\\n' -X POST http://127.0.0.1:5050/api/mp/encyclopedia/shares "
        "-H 'Content-Type: application/json' -d '{\"title\":\"\",\"parts\":[]}'; "
        "echo '---'; docker logs api-dev --tail 30",
        timeout=40,
    )
    print(stdout.read().decode("utf-8", "replace"))
    err = stderr.read().decode("utf-8", "replace")
    if err.strip():
        print(err[-1500:])
    client.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
