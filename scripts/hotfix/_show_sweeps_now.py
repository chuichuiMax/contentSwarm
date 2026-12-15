#!/usr/bin/env python3
"""Show sweep rows on the test server and recent bundle traffic."""
from __future__ import annotations

import os

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"

REMOTE = r"""
docker exec -e PYTHONIOENCODING=utf-8 -e PYTHONPATH=/app/package api-dev python - <<'PY'
import asyncio, json
from yuxi.storage.postgres.manager import pg_manager
from yuxi.storage.postgres.models_content import AdminPlatformBundle

async def main():
    await pg_manager.initialize()
    async with pg_manager.get_session() as db:
        row = await db.get(AdminPlatformBundle, "global")
        payload = row.payload if row else {}
        sweeps = payload.get("buildingSweeps") or []
        print("sweep_count", len(sweeps))
        print("updated_at", row.updated_at.isoformat() if row and row.updated_at else None)
        for item in sweeps:
            if not isinstance(item, dict):
                print("non_dict")
                continue
            print(json.dumps({
                "id": item.get("id"),
                "buildingId": item.get("buildingId"),
                "estate": item.get("estate") or item.get("buildingName") or item.get("name"),
                "customerName": item.get("customerName") or item.get("name"),
                "layout": item.get("layout"),
                "doorNo": item.get("doorNo"),
                "area": item.get("area"),
                "keys": sorted(item.keys()),
            }, ensure_ascii=True))
        print("payload_keys", sorted(payload.keys()))

asyncio.run(main())
PY
echo '--- access ---'
grep 'admin-platform/bundle' /var/log/nginx/access.log | tail -n 30
"""

client = paramiko.SSHClient()
client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
client.connect(HOST, username="root", password=PASSWORD, timeout=20)
_, stdout, stderr = client.exec_command(REMOTE, timeout=40)
print(stdout.read().decode("utf-8", "replace").encode("ascii", "replace").decode())
err = stderr.read().decode("utf-8", "replace")
if err.strip():
    print("ERR", err[-1500:].encode("ascii", "replace").decode())
client.close()
