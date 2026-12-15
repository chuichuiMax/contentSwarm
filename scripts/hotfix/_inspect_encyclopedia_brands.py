#!/usr/bin/env python3
"""Print each encyclopedia item title and whether content names a brand."""
from __future__ import annotations

import os
import textwrap

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
SCRIPT = textwrap.dedent(
    r"""
    import asyncio, json, os, re
    import asyncpg

    async def main():
        url = (os.environ.get("POSTGRES_URL") or "").replace("postgresql+asyncpg://", "postgresql://")
        conn = await asyncpg.connect(url)
        rows = await conn.fetch("select outline from encyclopedia_files order by created_at")
        for row in rows:
            outline = row["outline"]
            if isinstance(outline, str):
                outline = json.loads(outline)
            for part in (outline or {}).get("parts") or []:
                print("PART", part.get("title"))
                for item in part.get("items") or []:
                    title = item.get("title") or ""
                    content = item.get("content") or ""
                    print("---", title)
                    print(content[:400].replace("\n", " "))
                print()
        await conn.close()

    asyncio.run(main())
    """
)


def main() -> None:
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(HOST, username="root", password=PASSWORD, timeout=20)
    sftp = client.open_sftp()
    with sftp.file("/tmp/_inspect_encyclopedia_brands.py", "w") as handle:
        handle.write(SCRIPT)
    sftp.close()
    _, stdout, stderr = client.exec_command(
        "docker cp /tmp/_inspect_encyclopedia_brands.py api-dev:/tmp/_inspect_encyclopedia_brands.py "
        "&& docker exec -w /app api-dev python /tmp/_inspect_encyclopedia_brands.py",
        timeout=40,
    )
    data = stdout.read().decode("utf-8", "replace")
    path = "scripts/hotfix/_encyclopedia_brands.txt"
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(data)
    print("bytes", len(data))
    err = stderr.read().decode("utf-8", "replace")
    if err.strip():
        print(err[-400:])
    client.close()


if __name__ == "__main__":
    main()
