#!/usr/bin/env python3
"""Deploy sweep delete so a refresh does not restore the row."""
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
    "web/src/utils/adminPlatformBundle.js",
    "web/src/utils/adminPlatformBundleSync.js",
    "web/src/utils/adminPlatformStore.js",
    "web/src/views/admin/BuildingSweepPanel.vue",
)
CHECK = r"""
from yuxi.services.admin_platform_bundle_service import merge_bundle_payload
current = {"buildingSweeps": [{"id": "sweep-fede4cb1-1201", "doorNo": "1201"}, {"id": 2, "doorNo": "1202"}]}
incoming = {"buildingSweeps": [{"id": 2, "doorNo": "1202"}], "deletedRowIds": {"buildingSweeps": ["sweep-fede4cb1-1201"]}}
merged = merge_bundle_payload(current, incoming)
print([row["id"] for row in merged["buildingSweeps"]])
again = merge_bundle_payload(merged, {"buildingSweeps": current["buildingSweeps"]})
print([row["id"] for row in again["buildingSweeps"]])
"""


def main() -> None:
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(HOST, username="root", password=PASSWORD, timeout=20)
    sftp = client.open_sftp()
    for rel in FILES:
        sftp.put(str(ROOT / rel), f"/srv/contentswarm/{rel}")
        print("put", rel)
    with sftp.file("/tmp/_check_sweep_delete.py", "w") as handle:
        handle.write(CHECK)
    sftp.close()
    time.sleep(2)
    _, stdout, stderr = client.exec_command(
        "docker cp /tmp/_check_sweep_delete.py api-dev:/tmp/_check_sweep_delete.py && "
        "docker exec -w /app -e PYTHONPATH=/app/package api-dev python /tmp/_check_sweep_delete.py && "
        "curl -sS -m 8 http://127.0.0.1:8080/src/views/admin/BuildingSweepPanel.vue | grep -c rememberDeleted && "
        "curl -sS -m 8 -o /dev/null -w 'health:%{http_code}\\n' http://127.0.0.1:5050/api/system/health",
        timeout=40,
    )
    print(stdout.read().decode("utf-8", "replace").encode("ascii", "replace").decode())
    err = stderr.read().decode("utf-8", "replace")
    if err.strip():
        print(err[-400:].encode("ascii", "replace").decode())
    client.close()


if __name__ == "__main__":
    main()
