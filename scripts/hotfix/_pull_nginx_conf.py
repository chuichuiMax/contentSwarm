#!/usr/bin/env python3
from __future__ import annotations

import os
from pathlib import Path

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
LOCAL = Path(r"c:\hirunAI\cowxiao\contentSwarm\scripts\hotfix\_remote_nginx.conf")
REMOTE = "/etc/nginx/conf.d/contentswarm-dev-proxy.conf"


def main() -> None:
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(HOST, username="root", password=PASSWORD, timeout=20)
    sftp = client.open_sftp()
    sftp.get(REMOTE, str(LOCAL))
    sftp.close()
    client.close()
    print(LOCAL.stat().st_size)


if __name__ == "__main__":
    main()
