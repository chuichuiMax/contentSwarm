#!/usr/bin/env python3
from __future__ import annotations

import os
import time
from pathlib import Path

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
REPO = Path(__file__).resolve().parents[2]
FILES = [
    "web/src/views/admin/BuildingUnitGalleryView.vue",
    "web/src/views/admin/BuildingUnitFolderView.vue",
    "web/src/views/admin/BuildingDetailView.vue",
    "web/src/router/index.js",
    "web/src/utils/adminPlatformStore.js",
]


def run(c, cmd, timeout=60):
    chan = c.get_transport().open_session()
    chan.settimeout(timeout)
    chan.exec_command(cmd)
    chunks = []
    deadline = time.time() + timeout
    while time.time() < deadline:
        if chan.recv_ready():
            chunks.append(chan.recv(65535))
        if chan.recv_stderr_ready():
            chunks.append(chan.recv_stderr(65535))
        if chan.exit_status_ready():
            while chan.recv_ready():
                chunks.append(chan.recv(65535))
            while chan.recv_stderr_ready():
                chunks.append(chan.recv_stderr(65535))
            break
        time.sleep(0.05)
    else:
        chan.close()
        raise TimeoutError(cmd[:120])
    return b"".join(chunks).decode("utf-8", "replace")


def main() -> int:
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=PASSWORD, timeout=20)
    try:
        sftp = c.open_sftp()
        for rel in FILES:
            remote = f"/srv/contentswarm/{rel}"
            sftp.put(str(REPO / rel), remote)
            print("put", rel)
        sftp.close()
        check = run(
            c,
            "grep -n \"AdminPlatformBuildingUnitGallery\\|新建户型图库\" "
            "/srv/contentswarm/web/src/router/index.js "
            "/srv/contentswarm/web/src/views/admin/BuildingUnitGalleryView.vue | head -20",
        )
        print(check)
        time.sleep(2)
        logs = run(c, "docker logs web-dev --since 1m 2>&1 | tail -n 40")
        print(logs)
        return 0 if "AdminPlatformBuildingUnitGallery" in check and "新建户型图库" in check else 1
    finally:
        c.close()


if __name__ == "__main__":
    raise SystemExit(main())
