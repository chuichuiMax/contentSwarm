#!/usr/bin/env python3
from __future__ import annotations

import os
from pathlib import Path

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
LOCAL = Path(r"c:\hirunAI\cowxiao\contentSwarm\web\src\views\admin\ProductSolutionView.vue")
REMOTE = "/srv/contentswarm/web/src/views/admin/ProductSolutionView.vue"


def main() -> None:
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(HOST, username="root", password=PASSWORD, timeout=20)
    sftp = client.open_sftp()
    sftp.put(str(LOCAL), REMOTE)
    sftp.close()
    _, stdout, stderr = client.exec_command(
        "grep -n 'estateBuildingApi\\|buildingOptions' /srv/contentswarm/web/src/views/admin/ProductSolutionView.vue | head",
        timeout=20,
    )
    print(stdout.read().decode("utf-8", "replace"))
    err = stderr.read().decode("utf-8", "replace")
    if err.strip():
        print(err[-300:])
    client.close()


if __name__ == "__main__":
    main()
