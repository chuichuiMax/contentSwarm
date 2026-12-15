#!/usr/bin/env python3
"""Deploy product-plan document upload."""
from __future__ import annotations

import os
import time
from pathlib import Path

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
ROOT = Path(r"c:\hirunAI\cowxiao\contentSwarm")
FILES = (
    "backend/package/yuxi/services/estate_building_service.py",
    "backend/server/routers/estate_building_router.py",
    "web/src/apis/estate_building_api.js",
    "web/src/utils/planFiles.js",
    "web/src/views/admin/ProductSolutionView.vue",
    "web/src/views/admin/BuildingDetailView.vue",
)


def main() -> None:
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(HOST, username="root", password=PASSWORD, timeout=20)
    sftp = client.open_sftp()
    for rel in FILES:
        sftp.put(str(ROOT / rel), f"/srv/contentswarm/{rel}")
        print("put", rel)
    sftp.close()
    time.sleep(3)
    _, stdout, stderr = client.exec_command(
        "docker exec -w /app -e PYTHONPATH=/app/package api-dev python -c \""
        "from yuxi.services.estate_building_service import plan_upload_target; "
        "print(plan_upload_target('a.docx')[2])\" && "
        "curl -sS -m 12 -o /dev/null -w 'upload:%{http_code}\\n' -X POST http://127.0.0.1:8080/api/estate-buildings/admin-platform/plan-files && "
        "curl -sS -m 8 http://127.0.0.1:8080/src/views/admin/ProductSolutionView.vue | grep -c 'Word / Excel'",
        timeout=40,
    )
    print(stdout.read().decode("utf-8", "replace").encode("ascii", "replace").decode())
    err = stderr.read().decode("utf-8", "replace")
    if err.strip():
        print(err[-500:].encode("ascii", "replace").decode())
    client.close()


if __name__ == "__main__":
    main()
