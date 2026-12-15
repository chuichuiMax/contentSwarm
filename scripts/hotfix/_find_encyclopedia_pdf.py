#!/usr/bin/env python3
"""Find the encyclopedia source PDF and print brand-related lines."""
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
        "find /srv /tmp /var /app -iname '*材料介绍*' -o -iname '*encyclopedia*' 2>/dev/null | head -50; "
        "docker exec api-dev sh -c \"find /tmp /app -iname '*材料*' -o -iname '*.pdf' 2>/dev/null | head -40\"",
        timeout=40,
    )
    print(stdout.read().decode("utf-8", "replace"))
    err = stderr.read().decode("utf-8", "replace")
    if err.strip():
        print(err[-400:])
    client.close()


if __name__ == "__main__":
    main()
