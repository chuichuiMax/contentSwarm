#!/usr/bin/env python3
"""Dump sweep rows and find where the mini-program writes them."""
from __future__ import annotations

import os

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"

REMOTE = r"""
docker exec -i -e PYTHONIOENCODING=utf-8 -e PYTHONPATH=/app/package api-dev python - <<'PY'
import asyncio, json
from sqlalchemy import text
from yuxi.storage.postgres.manager import pg_manager

async def main():
    await pg_manager.initialize()
    async with pg_manager.get_session() as db:
        result = await db.execute(text("SELECT payload::text, updated_at::text FROM admin_platform_bundles WHERE id='global'"))
        row = result.first()
        if not row:
            print("empty")
            return
        payload = json.loads(row[0])
        sweeps = payload.get("buildingSweeps") or []
        print("updated_at", row[1])
        print("sweep_count", len(sweeps))
        for item in sweeps:
            if not isinstance(item, dict):
                continue
            keep = {k: item.get(k) for k in ("id", "buildingId", "estate", "customerName", "layout", "doorNo", "area", "decorStatus", "filler", "filledAt")}
            print(json.dumps(keep, ensure_ascii=True))

asyncio.run(main())
PY
echo '--- mp writes ---'
awk '$4 ~ /09\/Dec\/2026:07:(3[5-9]|4|5)/ && $0 ~ /wechatdevtools|MicroMessenger/ && $6 !~ /GET/ {print}' /var/log/nginx/access.log | tail -n 40
echo '--- bundle file ---'
find /srv /opt /root /home -name 'admin-platform-pc-bundle.mjs' -o -name '*sweep*' -path '*mini*' 2>/dev/null | head -n 20
"""

client = paramiko.SSHClient()
client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
client.connect(HOST, username="root", password=PASSWORD, timeout=20)
_, stdout, stderr = client.exec_command(REMOTE, timeout=40)
print(stdout.read().decode("utf-8", "replace").encode("ascii", "replace").decode())
err = stderr.read().decode("utf-8", "replace")
if err.strip():
    print("ERR", err[-2000:].encode("ascii", "replace").decode())
client.close()
