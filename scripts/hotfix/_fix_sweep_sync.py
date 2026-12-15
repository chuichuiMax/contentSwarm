#!/usr/bin/env python3
"""Deploy bidirectional bundle merge and give the blank sweep row an id."""
from __future__ import annotations

import os
import textwrap
import time
from pathlib import Path

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
ROOT = Path(r"c:\hirunAI\cowxiao\contentSwarm")
FILES = (
    "backend/package/yuxi/services/admin_platform_bundle_service.py",
    "web/src/utils/adminPlatformBundleSync.js",
    "web/src/views/admin/BuildingSweepPanel.vue",
    "web/src/views/admin/BuildingDetailView.vue",
    "web/src/views/admin/ProductSolutionView.vue",
)
CHECK = textwrap.dedent(
    """
    import asyncio
    import json

    from sqlalchemy.orm.attributes import flag_modified
    from yuxi.storage.postgres.manager import pg_manager
    from yuxi.storage.postgres.models_content import AdminPlatformBundle

    async def main():
        pg_manager.initialize()
        async with pg_manager.get_async_session_context() as db:
            row = await db.get(AdminPlatformBundle, "global")
            payload = dict(row.payload or {})
            sweeps = list(payload.get("buildingSweeps") or [])
            for item in sweeps:
                if str(item.get("doorNo") or "") == "1202" and not item.get("id"):
                    item["id"] = 2
            payload["buildingSweeps"] = sweeps
            row.payload = payload
            flag_modified(row, "payload")
            await db.commit()
        print(json.dumps([{"id": item.get("id"), "doorNo": item.get("doorNo")} for item in sweeps], ensure_ascii=True))

    asyncio.run(main())
    """
)


def main() -> None:
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(HOST, username="root", password=PASSWORD, timeout=20)
    sftp = client.open_sftp()
    for rel in FILES:
        sftp.put(str(ROOT / rel), f"/srv/contentswarm/{rel}")
        print("put", rel)
    with sftp.file("/tmp/_fix_sweep_id.py", "w") as handle:
        handle.write(CHECK)
    sftp.close()
    time.sleep(2)
    _, stdout, stderr = client.exec_command(
        "docker cp /tmp/_fix_sweep_id.py api-dev:/tmp/_fix_sweep_id.py && "
        "docker exec -w /app -e PYTHONPATH=/app/package api-dev python /tmp/_fix_sweep_id.py && "
        "curl -sS -m 8 -o /dev/null -w 'sync:%{http_code}\\n' http://127.0.0.1:8080/src/utils/adminPlatformBundleSync.js && "
        "curl -sS -m 8 http://127.0.0.1:8080/src/utils/adminPlatformBundleSync.js | grep -c mergeLists",
        timeout=60,
    )
    print(stdout.read().decode("utf-8", "replace").encode("ascii", "replace").decode())
    err = stderr.read().decode("utf-8", "replace")
    if err.strip():
        print(err[-400:].encode("ascii", "replace").decode())
    client.close()


if __name__ == "__main__":
    main()
