#!/usr/bin/env python3
"""Diff the building-list files on the test host against the local copies."""
from __future__ import annotations

import difflib
import os
from pathlib import Path

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
ROOT = Path(r"c:\hirunAI\cowxiao\contentSwarm")
FILES = (
    "backend/server/routers/mp_router.py",
    "backend/package/yuxi/services/estate_building_service.py",
    "backend/package/yuxi/repositories/estate_building_repository.py",
)

client = paramiko.SSHClient()
client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
client.connect(HOST, username="root", password=PASSWORD, timeout=20)
sftp = client.open_sftp()
for rel in FILES:
    remote = f"/srv/contentswarm/{rel}"
    with sftp.file(remote, "r") as handle:
        remote_text = handle.read().decode("utf-8").replace("\r\n", "\n").splitlines()
    local_text = (ROOT / rel).read_text(encoding="utf-8").replace("\r\n", "\n").splitlines()
    diff = list(difflib.unified_diff(remote_text, local_text, fromfile=f"remote/{rel}", tofile=rel, lineterm=""))
    print(f"===== {rel} remote {len(remote_text)} local {len(local_text)} diff {len(diff)}")
    if rel.endswith("mp_router.py"):
        kept = [line for line in diff if line.startswith(("@@", "+", "-")) and "estate" in line.lower() or line.startswith("@@")]
        # Print only hunks that are not huge: first 80 diff lines plus a marker if the file differs outside estate.
        print("\n".join(diff[:120]))
        print("... total diff lines", len(diff))
    else:
        print("\n".join(diff[:180]))
sftp.close()
client.close()
