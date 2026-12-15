#!/usr/bin/env python3
from __future__ import annotations

import os

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
CMD = r"""
echo '=== large logs ==='
find /var/lib/docker/containers /var/log /tmp /var/tmp -type f -size +50M -printf '%s %p\n' 2>/dev/null | sort -n | tail -30
echo '=== journal ==='
journalctl --disk-usage 2>/dev/null || true
echo '=== du ==='
du -xh --max-depth=1 /var /tmp /srv /root /home 2>/dev/null | sort -h | tail -25
"""


def main() -> None:
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(HOST, username="root", password=PASSWORD, timeout=20)
    _, stdout, stderr = client.exec_command(CMD, timeout=60)
    print(stdout.read().decode("utf-8", "replace"))
    err = stderr.read().decode("utf-8", "replace")
    if err.strip():
        print(err[-400:])
    client.close()


if __name__ == "__main__":
    main()
