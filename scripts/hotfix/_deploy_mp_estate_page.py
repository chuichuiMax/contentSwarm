#!/usr/bin/env python3
"""Deploy paginated mini-program building list and check a real page."""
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
    "backend/server/routers/mp_router.py",
    "backend/package/yuxi/services/estate_building_service.py",
    "backend/package/yuxi/repositories/estate_building_repository.py",
)
CHECK = textwrap.dedent(
    """
    import asyncio
    from yuxi.services.estate_building_service import list_estate_buildings
    from yuxi.storage.postgres.manager import pg_manager

    async def main():
        pg_manager.initialize()
        async with pg_manager.get_async_session_context() as db:
            first = await list_estate_buildings(db, page=1, page_size=10)
            second = await list_estate_buildings(db, page=2, page_size=10)
        ids1 = [item["id"] for item in first["buildings"]]
        ids2 = [item["id"] for item in second["buildings"]]
        print(len(ids1), first["total"], first["page"], first["page_size"], first["has_more"])
        print(len(ids2), len(set(ids1) & set(ids2)))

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
    with sftp.file("/tmp/_check_estate_page.py", "w") as handle:
        handle.write(CHECK)
    sftp.close()

    ready = ""
    for _ in range(15):
        time.sleep(2)
        _, stdout, _ = client.exec_command(
            "curl -sS -m 8 -o /dev/null -w 'health:%{http_code}\\n' http://127.0.0.1:5050/api/system/health || true",
            timeout=20,
        )
        text = stdout.read().decode("utf-8", "replace").strip()
        print(text)
        if text == "health:200":
            ready = text
            break
    if ready != "health:200":
        client.close()
        raise SystemExit(1)

    _, stdout, stderr = client.exec_command(
        "docker cp /tmp/_check_estate_page.py api-dev:/tmp/_check_estate_page.py && "
        "docker exec -w /app -e PYTHONPATH=/app/package api-dev python /tmp/_check_estate_page.py",
        timeout=60,
    )
    print(stdout.read().decode("utf-8", "replace").encode("ascii", "replace").decode())
    err = stderr.read().decode("utf-8", "replace")
    if err.strip():
        print(err[-800:].encode("ascii", "replace").decode())
    _, stdout, _ = client.exec_command(
        "python3 - <<'PY'\n"
        "import json, urllib.request\n"
        "spec = json.load(urllib.request.urlopen('http://127.0.0.1:5050/openapi.json', timeout=20))\n"
        "params = [item.get('name') for item in spec['paths']['/api/mp/estate-buildings']['get'].get('parameters', [])]\n"
        "print(params)\n"
        "PY",
        timeout=30,
    )
    print(stdout.read().decode("utf-8", "replace"))
    client.close()


if __name__ == "__main__":
    main()
