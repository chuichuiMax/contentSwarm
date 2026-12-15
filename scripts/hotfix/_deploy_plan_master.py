#!/usr/bin/env python3
"""Deploy product-plan sync that keeps the PC list."""
from __future__ import annotations

import os
import time
from pathlib import Path

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
ROOT = Path(r"c:\hirunAI\cowxiao\contentSwarm")
FILES = (
    "backend/package/yuxi/services/admin_platform_bundle_service.py",
    "backend/server/routers/mp_router.py",
    "web/src/utils/adminPlatformBundleSync.js",
    "web/src/utils/adminPlatformStore.js",
    "web/src/views/admin/BuildingDetailView.vue",
)
CHECK = r"""
from yuxi.services.admin_platform_bundle_service import merge_bundle_payload
current = {"plans": [{"id": 1, "estate": "old"}, {"id": 9, "estate": "pc"}]}
incoming = {"plans": [{"id": 9, "estate": "pc", "fileName": "new"}]}
replaced = merge_bundle_payload(current, incoming)
print("replaced", [row["id"] for row in replaced["plans"]])
kept = merge_bundle_payload(replaced, {"buildingSweeps": [{"id": 3, "doorNo": "1203"}]})
print("kept", [row["id"] for row in kept["plans"]], [row["id"] for row in kept["buildingSweeps"]])
"""


def main() -> None:
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(HOST, username="root", password=PASSWORD, timeout=20)
    sftp = client.open_sftp()
    for rel in FILES:
        sftp.put(str(ROOT / rel), f"/srv/contentswarm/{rel}")
        print("put", rel)
    with sftp.file("/tmp/_check_plan_master.py", "w") as handle:
        handle.write(CHECK)
    sftp.close()
    time.sleep(2)
    _, stdout, stderr = client.exec_command(
        "docker cp /tmp/_check_plan_master.py api-dev:/tmp/_check_plan_master.py && "
        "docker exec -w /app -e PYTHONPATH=/app/package api-dev python /tmp/_check_plan_master.py && "
        "curl -sS -m 8 http://127.0.0.1:8080/src/utils/adminPlatformBundleSync.js | grep -c PC_MASTER_DATASETS",
        timeout=40,
    )
    print(stdout.read().decode("utf-8", "replace").encode("ascii", "replace").decode())
    err = stderr.read().decode("utf-8", "replace")
    if err.strip():
        print(err[-400:].encode("ascii", "replace").decode())
    client.close()


if __name__ == "__main__":
    main()
