#!/usr/bin/env python3
"""Upload sweep sync and add the mini-program row that never reached the server."""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
ROOT = Path(r"c:\hirunAI\cowxiao\contentSwarm")
STORAGE = Path(
    r"C:\Users\10533\AppData\Local\微信开发者工具\User Data"
    r"\951d57c3b0d4d123263af4ca3af8baf4\WeappSimulator\WeappStorage"
    r"\storage_1295080113_o6zAJs_tF2vOIRop9pUQT1TvtygA.json"
)
FILES = (
    "backend/package/yuxi/services/admin_platform_bundle_service.py",
    "backend/server/routers/mp_router.py",
    "web/src/utils/adminPlatformBundleSync.js",
)

stored = json.loads(STORAGE.read_text(encoding="utf-8"))
local_rows = json.loads(stored["0"]["cs-admin-platform-building-sweeps-v1"]["data"])
haha = next(row for row in local_rows if row.get("id") == 3)

CHECK = r"""
import json
from sqlalchemy.orm.attributes import flag_modified
from yuxi.storage.postgres.manager import pg_manager
from yuxi.storage.postgres.models_content import AdminPlatformBundle
from yuxi.services.admin_platform_bundle_service import _merge_rows
import asyncio

haha = json.loads(open("/tmp/haha_sweep.json", encoding="utf-8").read())

def door(row):
    return (str(row.get("buildingId") or ""), str(row.get("doorNo") or "").strip())

async def main():
    pg_manager.initialize()
    async with pg_manager.get_async_session_context() as db:
        row = await db.get(AdminPlatformBundle, "global")
        payload = dict(row.payload or {})
        sweeps = [item for item in list(payload.get("buildingSweeps") or []) if isinstance(item, dict)]
        if not any(item.get("id") == haha.get("id") for item in sweeps):
            sweeps.insert(0, haha)
        real = {door(item) for item in sweeps if item.get("id") not in (None, "") and door(item)[1]}
        sweeps = [
            item for item in sweeps
            if not (item.get("id") in (None, "") and door(item)[1] and door(item) in real)
        ]
        payload["buildingSweeps"] = sweeps
        row.payload = payload
        flag_modified(row, "payload")
        await db.commit()
    merged = _merge_rows(
        [{"id": None, "buildingId": "b", "doorNo": "1202"}],
        [{"id": 2, "buildingId": "b", "doorNo": "1202"}, {"id": 3, "buildingId": "b", "doorNo": "1203"}],
    )
    print(json.dumps([
        {"id": item.get("id"), "doorNo": item.get("doorNo"), "customerName": item.get("customerName")}
        for item in sweeps
    ], ensure_ascii=True))
    print("merge_ids", [item.get("id") for item in merged])

asyncio.run(main())
"""


def main() -> None:
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(HOST, username="root", password=PASSWORD, timeout=20)
    sftp = client.open_sftp()
    for rel in FILES:
        sftp.put(str(ROOT / rel), f"/srv/contentswarm/{rel}")
        print("put", rel)
    with sftp.file("/tmp/haha_sweep.json", "w") as handle:
        handle.write(json.dumps(haha, ensure_ascii=False))
    with sftp.file("/tmp/_sync_haha_sweep.py", "w") as handle:
        handle.write(CHECK)
    sftp.close()
    time.sleep(2)
    _, stdout, stderr = client.exec_command(
        "docker cp /tmp/haha_sweep.json api-dev:/tmp/haha_sweep.json && "
        "docker cp /tmp/_sync_haha_sweep.py api-dev:/tmp/_sync_haha_sweep.py && "
        "docker exec -w /app -e PYTHONPATH=/app/package -e PYTHONIOENCODING=utf-8 api-dev python /tmp/_sync_haha_sweep.py && "
        "curl -sS -m 8 -o /dev/null -w 'put:%{http_code}\\n' -X PUT http://127.0.0.1:8080/api/mp/admin-platform/bundle && "
        "curl -sS -m 8 http://127.0.0.1:8080/src/utils/adminPlatformBundleSync.js | grep -c dropBlankIdDuplicates",
        timeout=60,
    )
    print(stdout.read().decode("utf-8", "replace").encode("ascii", "replace").decode())
    err = stderr.read().decode("utf-8", "replace")
    if err.strip():
        print(err[-500:].encode("ascii", "replace").decode())
    client.close()


if __name__ == "__main__":
    main()
