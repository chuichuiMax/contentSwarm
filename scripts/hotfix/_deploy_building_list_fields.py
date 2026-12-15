#!/usr/bin/env python3
from __future__ import annotations

import os
import time
from pathlib import Path

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
REPO = Path(__file__).resolve().parents[2]
LOCAL = REPO / "web/src/views/admin/BuildingManageView.vue"
REMOTE = "/srv/contentswarm/web/src/views/admin/BuildingManageView.vue"


def run(c, cmd, timeout=40):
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
        sftp.put(str(LOCAL), REMOTE)
        sftp.close()
        model = run(
            c,
            "grep -n \"attr\\|createdAt\" /srv/contentswarm/backend/package/yuxi/storage/postgres/models_content.py | head -20",
        )
        print(model)
        code = run(
            c,
            "curl -s -o /dev/null -w '%{http_code}' "
            "'http://127.0.0.1:5173/src/views/admin/BuildingManageView.vue'",
        ).strip()
        print("vite", code)
        logs = run(c, "docker logs web-dev --since 20s 2>&1 | grep -iE 'error|Internal' | tail -n 15 || true")
        print(logs)
        return 0 if code == "200" and "createdAt" in model else 1
    finally:
        c.close()


if __name__ == "__main__":
    raise SystemExit(main())
