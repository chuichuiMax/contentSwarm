#!/usr/bin/env python3
from __future__ import annotations

import os

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
CMD = r"""
date
grep 'admin-platform/buildings\|estate-buildings' /var/log/nginx/access.log | awk '$4 >= "[08/Dec/2026:07:36"' | tail -n 15
"""


def main() -> None:
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(HOST, username="root", password=PASSWORD, timeout=20)
    _, stdout, stderr = client.exec_command(CMD, timeout=20)
    print(stdout.read().decode("utf-8", "replace"))
    client.close()


if __name__ == "__main__":
    main()
