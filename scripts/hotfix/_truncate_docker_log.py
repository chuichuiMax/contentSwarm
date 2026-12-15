#!/usr/bin/env python3
from __future__ import annotations

import os

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
LOG = "/var/lib/docker/containers/02b731724c67afa5d81767b889e986c9ec705c5aa9aa0124e8362809ea016ddf/02b731724c67afa5d81767b889e986c9ec705c5aa9aa0124e8362809ea016ddf-json.log"
CMD = f"""
docker ps -a --no-trunc --format '{{{{.ID}}}} {{{{.Names}}}}' | awk 'index($1, "02b731724c67")==1 {{print}}'
truncate -s 0 {LOG}
df -h /
"""


def main() -> None:
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(HOST, username="root", password=PASSWORD, timeout=20)
    _, stdout, stderr = client.exec_command(CMD, timeout=30)
    print(stdout.read().decode("utf-8", "replace"))
    err = stderr.read().decode("utf-8", "replace")
    if err.strip():
        print(err[-400:])
    client.close()


if __name__ == "__main__":
    main()
