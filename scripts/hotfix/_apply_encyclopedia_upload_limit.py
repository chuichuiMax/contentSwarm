#!/usr/bin/env python3
from __future__ import annotations

import os
from pathlib import Path

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
ROOT = Path(r"c:\hirunAI\cowxiao\contentSwarm")


def main() -> None:
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(HOST, username="root", password=PASSWORD, timeout=20)
    sftp = client.open_sftp()
    sftp.put(str(ROOT / "scripts/hotfix/_remote_nginx.conf"), "/etc/nginx/conf.d/contentswarm-dev-proxy.conf")
    sftp.put(
        str(ROOT / "backend/server/routers/encyclopedia_router.py"),
        "/srv/contentswarm/backend/server/routers/encyclopedia_router.py",
    )
    sftp.close()
    _, stdout, stderr = client.exec_command(
        "nginx -t && nginx -s reload && nginx -T 2>/dev/null | grep -n 'encyclopedia/files\\|client_max_body_size'",
        timeout=20,
    )
    print(stdout.read().decode("utf-8", "replace").encode("ascii", "replace").decode())
    err = stderr.read().decode("utf-8", "replace")
    if err.strip():
        print(err[-400:].encode("ascii", "replace").decode())
    client.close()


if __name__ == "__main__":
    main()
