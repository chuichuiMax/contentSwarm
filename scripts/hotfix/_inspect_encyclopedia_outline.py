#!/usr/bin/env python3
"""Print encyclopedia outline titles from the test database."""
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
        rows = await conn.fetch("select id, name, outline from encyclopedia_files order by created_at")
        for row in rows:
            outline = row["outline"]
            if isinstance(outline, str):
                outline = json.loads(outline)
            parts = []
            for part in (outline or {}).get("parts") or []:
                items = []
                for item in part.get("items") or []:
                    title = item.get("title") if isinstance(item, dict) else str(item)
                    content = (item.get("content") if isinstance(item, dict) else "") or ""
                    items.append({"title": title, "content": content[:80]})
                groups = []
                for group in part.get("groups") or []:
                    groups.append(group.get("title") if isinstance(group, dict) else str(group))
                parts.append({"title": part.get("title"), "groups": groups, "items": items})
            print(json.dumps({"id": row["id"], "name": row["name"], "parts": parts}, ensure_ascii=True))
        await conn.close()

    asyncio.run(main())
    """
)


def main() -> None:
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(HOST, username="root", password=PASSWORD, timeout=20)
    sftp = client.open_sftp()
    with sftp.file("/tmp/_inspect_encyclopedia_outline.py", "w") as handle:
        handle.write(SCRIPT)
    sftp.close()
    _, stdout, stderr = client.exec_command(
        "docker cp /tmp/_inspect_encyclopedia_outline.py api-dev:/tmp/_inspect_encyclopedia_outline.py "
        "&& docker exec -w /app api-dev python /tmp/_inspect_encyclopedia_outline.py",
        timeout=40,
    )
    print(stdout.read().decode("utf-8", "replace"))
    err = stderr.read().decode("utf-8", "replace")
    if err.strip():
        print(err[-800:])
    client.close()


if __name__ == "__main__":
    main()
