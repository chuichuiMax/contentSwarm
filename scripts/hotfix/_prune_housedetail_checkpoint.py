#!/usr/bin/env python3
"""测试机 api-dev：仅 prune housedetail checkpoint，打印剔除数量（不跑爬取）。"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
DATA_ROOT = os.environ.get("HUNAN_LOUPAN_DATA", "/tmp/hunan-loupan-data")
REPO = Path(__file__).resolve().parents[2]
BODY = Path(__file__).resolve().with_name("_prune_housedetail_checkpoint_body.py")
OUT = Path(__file__).resolve().with_suffix(".out.txt")


def run(c, cmd: str, timeout=120) -> str:
    _, stdout, stderr = c.exec_command(cmd, timeout=timeout)
    return (stdout.read() + stderr.read()).decode("utf-8", "replace")


def main() -> int:
    if not BODY.is_file():
        print("missing body script", file=sys.stderr)
        return 1

    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=PASSWORD, timeout=20)
    try:
        remote_body = "/tmp/_prune_housedetail_checkpoint_body.py"
        sftp = c.open_sftp()
        sftp.put(str(BODY), remote_body)
        sftp.close()
        run(c, f"docker cp {remote_body} api-dev:{remote_body}", timeout=30)
        out = run(
            c,
            f"docker exec -w /app api-dev python {remote_body} {DATA_ROOT}",
            timeout=120,
        ).strip()
        OUT.write_text(out + "\n", encoding="utf-8")
        print(out)
        return 0 if "MISSING" not in out.splitlines()[0:1] and "INVALID" not in out else 1
    finally:
        c.close()


if __name__ == "__main__":
    raise SystemExit(main())