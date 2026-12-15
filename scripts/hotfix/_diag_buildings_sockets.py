#!/usr/bin/env python3
from __future__ import annotations

import os

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
CMD = r"""
echo '=== sockets ==='
ss -tnpio state established '( sport = :8080 )' | head -30
echo '=== web since ==='
docker logs web-dev --since 15m 2>&1 | grep -v 'ENOENT' | grep -v 'EISDIR' | tail -40
"""


def main() -> None:
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(HOST, username="root", password=PASSWORD, timeout=20)
    _, stdout, stderr = client.exec_command(CMD, timeout=25)
    print(stdout.read().decode("utf-8", "replace"))
    err = stderr.read().decode("utf-8", "replace")
    if err.strip():
        print(err[-400:])
    client.close()


if __name__ == "__main__":
    main()
