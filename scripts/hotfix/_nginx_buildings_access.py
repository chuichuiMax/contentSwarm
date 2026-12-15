#!/usr/bin/env python3
from __future__ import annotations

import os

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
CMD = r"""
date
tail -n 80 /var/log/nginx/access.log | grep -E 'buildings|estate| 499 | 502 | 504 ' || tail -n 40 /var/log/nginx/access.log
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
