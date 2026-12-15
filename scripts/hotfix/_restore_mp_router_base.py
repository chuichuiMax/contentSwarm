#!/usr/bin/env python3
"""See whether the test host git copy can restore the previous mp router."""
from __future__ import annotations

import os

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"


def main() -> None:
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(HOST, username="root", password=PASSWORD, timeout=20)
    _, stdout, stderr = client.exec_command(
        "cd /srv/contentswarm && git rev-parse --short HEAD && "
        "git grep -n 'MpSharedSubmissionCreate\\|encyclopedia/files' HEAD -- backend/server/routers/mp_router.py backend/package/yuxi/services/requirement_list_service.py || true",
        timeout=30,
    )
    print(stdout.read().decode("utf-8", "replace"))
    err = stderr.read().decode("utf-8", "replace")
    if err.strip():
        print(err[-800:])
    client.close()


if __name__ == "__main__":
    main()
