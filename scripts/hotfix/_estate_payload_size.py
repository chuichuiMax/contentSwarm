#!/usr/bin/env python3
"""Measure the estate list payload and find long-lived public connections."""
from __future__ import annotations

import os
import textwrap

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
SCRIPT = textwrap.dedent(
    """
    import asyncio, json, os, time
    import asyncpg

    async def main():
        url = (os.environ.get("POSTGRES_URL") or "").replace("postgresql+asyncpg://", "postgresql://")
        conn = await asyncpg.connect(url)
        started = time.perf_counter()
        rows = await conn.fetch("select * from estate_buildings")
        elapsed = time.perf_counter() - started
        raw = json.dumps([dict(row) for row in rows], default=str, ensure_ascii=False)
        await conn.close()
        print(json.dumps({"rows": len(rows), "bytes": len(raw.encode()), "query_s": round(elapsed, 3)}, ensure_ascii=True))

    asyncio.run(main())
    """
)


def main() -> None:
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(HOST, username="root", password=PASSWORD, timeout=20)
    sftp = client.open_sftp()
    with sftp.file("/tmp/_estate_payload.py", "w") as handle:
        handle.write(SCRIPT)
    sftp.close()
    _, stdout, stderr = client.exec_command(
        "docker cp /tmp/_estate_payload.py api-dev:/tmp/_estate_payload.py && "
        "docker exec -w /app api-dev python /tmp/_estate_payload.py && "
        "echo '=== timers ===' && ss -tno state established dst 220.168.34.198 | head -20 && "
        "echo '=== nginx access ===' && ls -lh /var/log/nginx 2>/dev/null | head",
        timeout=40,
    )
    print(stdout.read().decode("utf-8", "replace"))
    err = stderr.read().decode("utf-8", "replace")
    if err.strip():
        print(err[-400:])
    client.close()


if __name__ == "__main__":
    main()
