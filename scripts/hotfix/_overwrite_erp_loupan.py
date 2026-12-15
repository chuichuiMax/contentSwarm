#!/usr/bin/env python3
"""Overwrite the existing 中海·寰宇未来 row with the Fang.com record."""
from __future__ import annotations

import json
import os
import textwrap

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
SCRIPT = textwrap.dedent(
    """
    import asyncio, json, os
    from datetime import datetime, timezone
    import asyncpg

    ROW = {
        "name": "中海·寰宇未来",
        "code": "F2710204210",
        "source": "房天下",
        "city": "长沙市",
        "district": "岳麓区",
        "address": "岳麓区望岳街道杜鹃路万达广场旁",
        "attr": "现盘",
        "type": "毛坯",
        "price": "13600",
    }

    async def main():
        url = (os.environ.get("POSTGRES_URL") or "").replace("postgresql+asyncpg://", "postgresql://")
        conn = await asyncpg.connect(url)
        current = await conn.fetch(
            "select id, code, name, source, district, address, price_per_sqm from estate_buildings where source = 'ERP' order by name"
        )
        target = await conn.fetchrow("select id, code from estate_buildings where name = $1", ROW["name"])
        if target is None:
            print(json.dumps({"error": "missing", "erp": [dict(row) for row in current]}, ensure_ascii=True))
            await conn.close()
            return
        taken = await conn.fetchval(
            "select id from estate_buildings where code = $1 and id <> $2",
            ROW["code"],
            target["id"],
        )
        code = target["code"] if taken else ROW["code"]
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        await conn.execute(
            \"\"\"
            update estate_buildings set
                code = $2,
                source = $3,
                province = '湖南省',
                city = $4,
                district = $5,
                address = $6,
                attr = $7,
                type = $8,
                company = '',
                creator = '',
                developer = '',
                property_company = '暂无资料',
                price_per_sqm = $9,
                updated_at = $10
            where id = $1
            \"\"\",
            target["id"], code, ROW["source"], ROW["city"], ROW["district"], ROW["address"],
            ROW["attr"], ROW["type"], ROW["price"], now,
        )
        updated = await conn.fetchrow(
            "select name, code, source, city, district, address, attr, type, price_per_sqm from estate_buildings where id = $1",
            target["id"],
        )
        remaining = await conn.fetch(
            "select name, source, district, address, price_per_sqm from estate_buildings where source = 'ERP' order by name"
        )
        await conn.close()
        print(json.dumps({
            "updated": dict(updated),
            "code_kept": bool(taken),
            "erp_remaining": [dict(row) for row in remaining],
        }, ensure_ascii=True))

    asyncio.run(main())
    """
)


def main() -> None:
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(HOST, username="root", password=PASSWORD, timeout=20)
    sftp = client.open_sftp()
    with sftp.file("/tmp/_overwrite_erp_loupan.py", "w") as handle:
        handle.write(SCRIPT)
    sftp.close()
    _, stdout, stderr = client.exec_command(
        "docker cp /tmp/_overwrite_erp_loupan.py api-dev:/tmp/_overwrite_erp_loupan.py && "
        "docker exec -w /app api-dev python /tmp/_overwrite_erp_loupan.py",
        timeout=40,
    )
    print(stdout.read().decode("utf-8", "replace"))
    err = stderr.read().decode("utf-8", "replace")
    if err.strip():
        print(err[-800:])
    client.close()


if __name__ == "__main__":
    main()
