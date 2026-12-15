#!/usr/bin/env python3
from __future__ import annotations

import os
import textwrap

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
SCRIPT = textwrap.dedent(
    """
    import asyncio, json, os
    import asyncpg

    async def main():
        url = (os.environ.get("POSTGRES_URL") or "").replace("postgresql+asyncpg://", "postgresql://")
        conn = await asyncpg.connect(url)
        rows = await conn.fetch(
            "select id, name from estate_buildings where name like '%望%' or name like '%入画%' or name like '%山%' order by name limit 30"
        )
        ids = [
            "fede4cb1-ca9f-4fe1-88cf-fd926f667e9f",
            "fd52aec2-2542-42ab-b343-7a777c95bb10",
            "03e70e90-c9f2-4b09-9f6f-9ec18b17f0f3",
        ]
        recent = await conn.fetch("select id, name from estate_buildings where id = any($1::text[])", ids)
        await conn.close()
        print(json.dumps({
            "matched": [dict(row) for row in rows],
            "recent": [dict(row) for row in recent],
        }, ensure_ascii=True))

    asyncio.run(main())
    """
)


def main() -> None:
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(HOST, username="root", password=PASSWORD, timeout=20)
    sftp = client.open_sftp()
    with sftp.file("/tmp/_find_unit_building.py", "w") as handle:
        handle.write(SCRIPT)
    sftp.close()
    _, stdout, stderr = client.exec_command(
        "grep 'admin-platform/buildings/' /var/log/nginx/access.log | tail -n 15; "
        "docker cp /tmp/_find_unit_building.py api-dev:/tmp/_find_unit_building.py && "
        "docker exec -w /app api-dev python /tmp/_find_unit_building.py",
        timeout=40,
    )
    print(stdout.read().decode("utf-8", "replace").encode("ascii", "replace").decode())
    err = stderr.read().decode("utf-8", "replace")
    if err.strip():
        print(err[-400:].encode("ascii", "replace").decode())
    client.close()


if __name__ == "__main__":
    main()
