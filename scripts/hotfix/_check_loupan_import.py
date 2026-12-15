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
            "select name, source, district, city, price_per_sqm, address from estate_buildings "
            "where name in ('卓越·朗宋', '建发玖洲和玺', '中海·寰宇未来') order by name"
        )
        counts = await conn.fetch("select source, count(*) as n from estate_buildings group by source order by n desc")
        await conn.close()
        print(json.dumps({
            "rows": [dict(row) for row in rows],
            "sources": [{ "source": row["source"], "n": row["n"] } for row in counts],
        }, ensure_ascii=True))

    asyncio.run(main())
    """
)


def main() -> None:
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(HOST, username="root", password=PASSWORD, timeout=20)
    sftp = client.open_sftp()
    with sftp.file("/tmp/_check_loupan_import.py", "w") as handle:
        handle.write(SCRIPT)
    sftp.close()
    _, stdout, stderr = client.exec_command(
        "docker cp /tmp/_check_loupan_import.py api-dev:/tmp/_check_loupan_import.py && "
        "docker exec -w /app api-dev python /tmp/_check_loupan_import.py",
        timeout=40,
    )
    print(stdout.read().decode("utf-8", "replace"))
    err = stderr.read().decode("utf-8", "replace")
    if err.strip():
        print(err[-500:])
    client.close()


if __name__ == "__main__":
    main()
