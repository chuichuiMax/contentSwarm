#!/usr/bin/env python3
from __future__ import annotations

import os
from pathlib import Path

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
ROOT = Path(r"c:\hirunAI\cowxiao\contentSwarm")
CONF = ROOT / "docker/nginx/contentswarm-host-dev-proxy.conf"
ROUTER = ROOT / "backend/server/routers/encyclopedia_router.py"


def main() -> None:
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(HOST, username="root", password=PASSWORD, timeout=20)
    _, stdout, _ = client.exec_command(
        "grep -Rsl '测试机宿主机 Nginx' /etc/nginx || true",
        timeout=20,
    )
    paths = [line.strip() for line in stdout.read().decode().splitlines() if line.strip()]
    print("configs", paths)
    if len(paths) != 1:
        raise SystemExit(f"expected one nginx config, got {paths}")
    remote = paths[0]
    sftp = client.open_sftp()
    sftp.put(str(CONF), remote)
    sftp.put(str(ROUTER), "/srv/contentswarm/backend/server/routers/encyclopedia_router.py")
    sftp.close()
    _, stdout, stderr = client.exec_command(
        f"nginx -t && nginx -s reload && nginx -T 2>/dev/null | grep -n 'encyclopedia/files\\|client_max_body_size' | head -20",
        timeout=20,
    )
    print(stdout.read().decode("utf-8", "replace").encode("ascii", "replace").decode())
    err = stderr.read().decode("utf-8", "replace")
    if err.strip():
        print(err[-500:].encode("ascii", "replace").decode())
    client.close()


if __name__ == "__main__":
    main()
