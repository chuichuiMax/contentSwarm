#!/usr/bin/env python3
from __future__ import annotations

import os

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"


def main() -> None:
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(HOST, username="root", password=PASSWORD, timeout=20)
    _, stdout, _ = client.exec_command("nginx -T 2>/dev/null | grep -n 'configuration file\\|listen 8080\\|client_max_body_size'", timeout=20)
    print(stdout.read().decode("utf-8", "replace").encode("ascii", "replace").decode())
    client.close()


if __name__ == "__main__":
    main()
