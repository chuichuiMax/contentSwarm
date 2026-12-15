#!/usr/bin/env python3
from __future__ import annotations

import os
from pathlib import Path

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
REPO = Path(__file__).resolve().parents[2]
FILES = [
    "backend/scripts/hunan_fang_loupan_pipeline.py",
    "backend/scripts/scrape_fang_hunan_housedetail.py",
    "backend/package/yuxi/services/fang_loupan_list_rules.py",
]


def run(c, cmd: str, timeout=60) -> str:
    _, stdout, stderr = c.exec_command(cmd, timeout=timeout)
    return (stdout.read() + stderr.read()).decode("utf-8", "replace")


def main() -> int:
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=PASSWORD, timeout=20)
    try:
        sftp = c.open_sftp()
        for rel in FILES:
            local = REPO / rel
            remote = f"/srv/contentswarm/{rel.replace(chr(92), '/')}"
            run(c, f"mkdir -p '{Path(remote).parent.as_posix()}'", timeout=20)
            sftp.put(str(local), remote)
            if rel.startswith("backend/package/"):
                container = "/app/package/" + rel[len("backend/package/") :].replace("\\", "/")
            else:
                container = "/app/" + rel[len("backend/") :].replace("\\", "/")
            print(run(c, f"docker cp '{remote}' api-dev:{container}", timeout=30))
            print("PUT", rel)
        sftp.close()
        return 0
    finally:
        c.close()


if __name__ == "__main__":
    raise SystemExit(main())