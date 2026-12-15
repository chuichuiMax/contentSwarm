#!/usr/bin/env python3
"""Deploy the building-detail data alignment to the test host."""
from __future__ import annotations

import os
from pathlib import Path

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
ROOT = Path(r"c:\hirunAI\cowxiao\contentSwarm")
FILES = (
    "web/src/utils/adminPlatformStore.js",
    "web/src/utils/adminPlatformBundle.js",
    "web/src/utils/adminPlatformBundleSync.js",
    "web/src/views/admin/BuildingDetailView.vue",
    "web/src/views/admin/BuildingSweepPanel.vue",
    "web/src/views/admin/ProductSolutionView.vue",
)

client = paramiko.SSHClient()
client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
client.connect(HOST, username="root", password=PASSWORD, timeout=20)
sftp = client.open_sftp()
for rel in FILES:
    sftp.put(str(ROOT / rel), f"/srv/contentswarm/{rel}")
    print("put", rel)
sftp.close()
_, stdout, stderr = client.exec_command(
    "curl -sS -m 8 -o /tmp/store.js -w 'store:%{http_code}\\n' http://127.0.0.1:8080/src/utils/adminPlatformStore.js; "
    "curl -sS -m 8 -o /tmp/sync.js -w 'sync:%{http_code}\\n' http://127.0.0.1:8080/src/utils/adminPlatformBundleSync.js; "
    "grep -c plansForBuilding /tmp/store.js; "
    "grep -c ensureAdminPlatformBundle /tmp/sync.js",
    timeout=30,
)
print(stdout.read().decode("utf-8", "replace"))
err = stderr.read().decode("utf-8", "replace")
if err.strip():
    print(err[-300:].encode("ascii", "replace").decode())
client.close()
