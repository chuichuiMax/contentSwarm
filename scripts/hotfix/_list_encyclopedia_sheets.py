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
            "select id, name, outline from encyclopedia_files where name like '%20260617%' or name like '%基础材料%'"
        )
        await conn.close()
        out = []
        for row in rows:
            outline = row["outline"]
            if isinstance(outline, str):
                outline = json.loads(outline)
            sheets = (outline or {}).get("sheets") or []
            out.append({
                "id": row["id"],
                "name": row["name"],
                "sheets": sheets,
            })
        print(json.dumps(out, ensure_ascii=True))

    asyncio.run(main())
    """
)


def main() -> None:
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(HOST, username="root", password=PASSWORD, timeout=20)
    sftp = client.open_sftp()
    with sftp.file("/tmp/_list_encyclopedia_sheets.py", "w") as handle:
        handle.write(SCRIPT)
    sftp.close()
    _, stdout, stderr = client.exec_command(
        "docker cp /tmp/_list_encyclopedia_sheets.py api-dev:/tmp/_list_encyclopedia_sheets.py && "
        "docker exec -w /app api-dev python /tmp/_list_encyclopedia_sheets.py",
        timeout=40,
    )
    print(stdout.read().decode("utf-8", "replace"))
    err = stderr.read().decode("utf-8", "replace")
    if err.strip():
        print(err[-600:])
    client.close()


if __name__ == "__main__":
    main()
