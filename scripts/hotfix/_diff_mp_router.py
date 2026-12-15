#!/usr/bin/env python3
"""Download the test host mp_router and diff it against the local file."""
from __future__ import annotations

import difflib
import os
from pathlib import Path

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
LOCAL = Path(r"c:\hirunAI\cowxiao\contentSwarm\backend\server\routers\mp_router.py")
REMOTE = "/srv/contentswarm/backend/server/routers/mp_router.py"
OUT = Path(r"c:\hirunAI\cowxiao\contentSwarm\scripts\hotfix\_remote_mp_router.py")

client = paramiko.SSHClient()
client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
client.connect(HOST, username="root", password=PASSWORD, timeout=20)
sftp = client.open_sftp()
sftp.get(REMOTE, str(OUT))
sftp.close()
client.close()

local = LOCAL.read_text(encoding="utf-8").replace("\r\n", "\n").splitlines()
remote = OUT.read_text(encoding="utf-8").replace("\r\n", "\n").splitlines()
diff = list(difflib.unified_diff(remote, local, fromfile="remote", tofile="local", lineterm=""))
print(f"remote_lines {len(remote)} local_lines {len(local)} diff_lines {len(diff)}")
print("\n".join(diff[:200]))
