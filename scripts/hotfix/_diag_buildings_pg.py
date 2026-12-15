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
        activity = await conn.fetch(
            \"\"\"
            select pid, state, wait_event_type, wait_event,
                   now()-query_start as age, left(query, 180) as query
            from pg_stat_activity
            where datname = current_database() and state <> 'idle'
            order by query_start nulls last
            \"\"\"
        )
        count = await conn.fetchval("select count(*) from estate_buildings")
        await conn.close()
        print(json.dumps({
            "count": count,
            "activity": [
                {
                    "pid": row["pid"],
                    "state": row["state"],
                    "wait": row["wait_event_type"],
                    "event": row["wait_event"],
                    "age": str(row["age"]),
                    "query": row["query"],
                }
                for row in activity
            ],
        }, ensure_ascii=True))

    asyncio.run(main())
    """
)
CMD = r"""
echo '=== conns ==='
ss -tn state established '( sport = :8080 or sport = :5050 or sport = :5173 )' | awk 'NR==1 || /:8080|:5050|:5173/' | head -40
echo '=== api tail ==='
docker logs api-dev --since 3m 2>&1 | tail -30
"""


def main() -> None:
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(HOST, username="root", password=PASSWORD, timeout=20)
    sftp = client.open_sftp()
    with sftp.file("/tmp/_diag_buildings_pg.py", "w") as handle:
        handle.write(SCRIPT)
    sftp.close()
    _, stdout, stderr = client.exec_command(
        "docker cp /tmp/_diag_buildings_pg.py api-dev:/tmp/_diag_buildings_pg.py && "
        "docker exec -w /app api-dev python /tmp/_diag_buildings_pg.py && "
        + CMD,
        timeout=40,
    )
    print(stdout.read().decode("utf-8", "replace"))
    err = stderr.read().decode("utf-8", "replace")
    if err.strip():
        print(err[-500:])
    client.close()


if __name__ == "__main__":
    main()
