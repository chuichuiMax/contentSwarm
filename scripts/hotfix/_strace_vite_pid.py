#!/usr/bin/env python3
from __future__ import annotations

import os

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
CMD = r"""
timeout 4 strace -f -p 3270375 -s 180 -e trace=openat,read,write,newfstatat 2>&1 | head -80 || true
"""


def main() -> None:
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(HOST, username="root", password=PASSWORD, timeout=20)
    _, stdout, stderr = client.exec_command(CMD, timeout=20)
    out = stdout.read().decode("utf-8", "replace")
    err = stderr.read().decode("utf-8", "replace")
    print(out[-6000:] if len(out) > 6000 else out)
    if err.strip():
        print(err[-300:])
    client.close()


if __name__ == "__main__":
    main()
