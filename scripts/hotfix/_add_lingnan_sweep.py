#!/usr/bin/env python3
"""Add the Lingnan sweep record and keep later bundle saves from dropping it."""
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
    "web/src/views/admin/BuildingSweepPanel.vue",
)
CHECK = textwrap.dedent(
    r"""
    import asyncio
    import json

    from yuxi.services.admin_platform_bundle_service import get_admin_platform_bundle, put_admin_platform_bundle
    from yuxi.storage.postgres.manager import pg_manager

    RECORD = {
        "id": "sweep-fede4cb1-1201",
        "buildingId": "fede4cb1-ca9f-4fe1-88cf-fd926f667e9f",
        "estate": "\u4e2d\u94c1\u00b7\u5cad\u5357\u5e9c",
        "customerName": "\u94c1\u9524",
        "layout": "3\u623f\u4e24\u5385",
        "doorNo": "1201",
        "area": "143",
        "decorStatus": "\u221a (\u5df2\u9009\u9e3f\u626c)",
        "situation": "\u9e3f\u626c",
        "competitor": "",
        "filler": "\u5f90\u94c1\u9524\u5b50",
        "filledAt": "20261209 14:28",
    }

    async def main():
        pg_manager.initialize()
        async with pg_manager.get_async_session_context() as db:
            current = await get_admin_platform_bundle(db)
            bundle = dict(current.get("bundle") or {})
            sweeps = [
                row
                for row in list(bundle.get("buildingSweeps") or [])
                if not (str(row.get("doorNo") or "") == "1201" and "\u5cad\u5357" in str(row.get("estate") or ""))
            ]
            sweeps.insert(0, RECORD)
            bundle["buildingSweeps"] = sweeps
            saved = await put_admin_platform_bundle(db, bundle, updated_by="sweep-align")
            again = await get_admin_platform_bundle(db)
        rows = again.get("bundle", {}).get("buildingSweeps") or []
        hit = next((row for row in rows if str(row.get("doorNo")) == "1201"), None)
        print(saved.get("updatedAt"))
        print(len(rows))
        print(json.dumps(hit, ensure_ascii=True) if hit else "missing")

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
    with sftp.file("/tmp/_add_lingnan_sweep.py", "w") as handle:
        handle.write(CHECK)
    sftp.close()
    time.sleep(2)
    _, stdout, stderr = client.exec_command(
        "docker cp /tmp/_add_lingnan_sweep.py api-dev:/tmp/_add_lingnan_sweep.py && "
        "docker exec -w /app -e PYTHONPATH=/app/package api-dev python /tmp/_add_lingnan_sweep.py",
        timeout=60,
    )
    print(stdout.read().decode("utf-8", "replace").encode("ascii", "replace").decode())
    err = stderr.read().decode("utf-8", "replace")
    if err.strip():
        print(err[-500:].encode("ascii", "replace").decode())
    client.close()


if __name__ == "__main__":
    main()
