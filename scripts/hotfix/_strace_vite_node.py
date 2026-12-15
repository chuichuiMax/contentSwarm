#!/usr/bin/env python3
from __future__ import annotations

import os

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
CMD = r"""
docker top web-dev
echo '=== node ==='
nodepid=$(docker top web-dev -eo pid,args | awk '/node|vite/ {print $1; exit}')
echo "nodepid=$nodepid"
timeout 4 strace -f -p "$nodepid" -s 160 -e trace=openat,read,write 2>&1 | head -60 || true
"""


def main() -> None:
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(HOST, username="root", password=PASSWORD, timeout=20)
    _, stdout, stderr = client.exec_command(CMD, timeout=20)
    print(stdout.read().decode("utf-8", "replace"))
    err = stderr.read().decode("utf-8", "replace")
    if err.strip():
        print(err[-300:])
    client.close()


if __name__ == "__main__":
    main()
