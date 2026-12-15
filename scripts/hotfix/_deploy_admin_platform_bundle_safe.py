#!/usr/bin/env python3
"""Deploy the PC-aligned building-detail bundle without overwriting saved data."""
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
    "backend/package/yuxi/storage/postgres/models_content.py",
    "backend/server/routers/mp_router.py",
    "backend/server/routers/estate_building_router.py",
    "web/src/utils/adminPlatformBundle.js",
    "web/src/utils/adminPlatformBundleSync.js",
    "web/src/utils/adminPlatformStore.js",
)
CHECK = textwrap.dedent(
    """
    import asyncio
    from yuxi.services.admin_platform_bundle_service import (
        ensure_admin_platform_bundle_table,
        get_admin_platform_bundle,
    )
    from yuxi.storage.postgres.manager import pg_manager

    async def main():
        pg_manager.initialize()
        async with pg_manager.get_async_session_context() as db:
            await ensure_admin_platform_bundle_table(db)
            current = await get_admin_platform_bundle(db)
        bundle = current.get("bundle") or {}
        print("keys", sorted(bundle.keys()))
        print("updated", current.get("updatedAt"))

    asyncio.run(main())
    """
)


def main() -> None:
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(HOST, username="root", password=PASSWORD, timeout=20)
    sftp = client.open_sftp()
    for rel in FILES:
        remote = f"/srv/contentswarm/{rel}"
        sftp.put(str(ROOT / rel), remote)
        print("put", rel)
    with sftp.file("/tmp/_check_admin_platform_bundle.py", "w") as handle:
        handle.write(CHECK)
    sftp.close()

    ready = ""
    logs = ""
    for _ in range(20):
        time.sleep(2)
        _, stdout, _ = client.exec_command(
            "curl -sS -m 8 -o /dev/null -w 'health:%{http_code} mp:%{http_code}\\n' "
            "http://127.0.0.1:5050/api/system/health || true; "
            "curl -sS -m 8 -o /dev/null -w 'mp:%{http_code}\\n' "
            "http://127.0.0.1:5050/api/mp/admin-platform/bundle || true; "
            "curl -sS -m 8 -o /dev/null -w 'pc:%{http_code}\\n' "
            "http://127.0.0.1:5050/api/estate-buildings/admin-platform/bundle || true",
            timeout=30,
        )
        text = stdout.read().decode("utf-8", "replace")
        print(text.strip())
        if "mp:401" in text and "pc:401" in text and "health:200" in text:
            ready = text
            break
        _, stdout, stderr = client.exec_command("docker logs api-dev --tail 40", timeout=20)
        logs = stdout.read().decode("utf-8", "replace") + stderr.read().decode("utf-8", "replace")
    if not ready:
        print("---logs---")
        print("\n".join(logs.splitlines()[-40:]).encode("ascii", "replace").decode())
        client.close()
        raise SystemExit(1)

    _, stdout, stderr = client.exec_command(
        "docker cp /tmp/_check_admin_platform_bundle.py api-dev:/tmp/_check_admin_platform_bundle.py && "
        "docker exec -w /app -e PYTHONPATH=/app/package api-dev python /tmp/_check_admin_platform_bundle.py && "
        "curl -sS -m 8 -o /dev/null -w 'store:%{http_code}\\n' "
        "http://127.0.0.1:8080/src/utils/adminPlatformStore.js && "
        "curl -sS -m 8 http://127.0.0.1:8080/src/utils/adminPlatformStore.js | grep -c scheduleAdminPlatformBundleSync",
        timeout=60,
    )
    print(stdout.read().decode("utf-8", "replace").encode("ascii", "replace").decode())
    err = stderr.read().decode("utf-8", "replace")
    if err.strip():
        print(err[-600:].encode("ascii", "replace").decode())
    client.close()


if __name__ == "__main__":
    main()
