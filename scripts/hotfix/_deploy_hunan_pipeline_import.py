#!/usr/bin/env python3
from __future__ import annotations

import os
from pathlib import Path

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
REPO = Path(__file__).resolve().parents[2]
REL = "backend/scripts/hunan_fang_loupan_pipeline.py"


def run(c, cmd: str, timeout=60) -> str:
    _, stdout, stderr = c.exec_command(cmd, timeout=timeout)
    return (stdout.read() + stderr.read()).decode("utf-8", "replace")


def main() -> int:
    local = REPO / REL
    remote = f"/srv/contentswarm/{REL}"
    container = "/app/scripts/hunan_fang_loupan_pipeline.py"
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=PASSWORD, timeout=20)
    try:
        sftp = c.open_sftp()
        sftp.put(str(local), remote)
        sftp.close()
        print(run(c, f"docker cp '{remote}' api-dev:{container}", timeout=30))
        return 0
    finally:
        c.close()


if __name__ == "__main__":
    raise SystemExit(main())