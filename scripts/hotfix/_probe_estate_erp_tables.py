#!/usr/bin/env python3
"""Probe test server PostgreSQL for estate_informations / project_informations."""

from __future__ import annotations

import os
import time
from pathlib import Path

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
OUT = Path(__file__).resolve().with_suffix(".out.txt")

REMOTE = r'''
import asyncio, asyncpg, re

async def main():
    import os
    url = (os.environ.get("POSTGRES_URL") or "").replace("postgresql+asyncpg://", "postgresql://")
    if not url:
        raise SystemExit("POSTGRES_URL missing")
    conn = await asyncpg.connect(url)
    try:
        tables = await conn.fetch(
            """
            select table_name from information_schema.tables
            where table_schema='public'
              and (table_name ilike '%estate%' or table_name ilike '%project%')
            order by 1
            """
        )
        print("TABLES", [r["table_name"] for r in tables])
        for tn in ("estate_buildings", "estate_informations", "project_informations"):
            exists = await conn.fetchval("select to_regclass($1)", "public." + tn)
            if not exists:
                print(tn, "MISSING")
                continue
            cols = await conn.fetch(
                """
                select column_name, data_type
                from information_schema.columns
                where table_schema='public' and table_name=$1
                order by ordinal_position
                """,
                tn,
            )
            print("COLS", tn, [dict(r) for r in cols])
            n = await conn.fetchval(f"select count(*) from {tn}")
            print("COUNT", tn, n)
            sample = await conn.fetch(f"select * from {tn} limit 2")
            for row in sample:
                print("SAMPLE", tn, dict(row))
        if await conn.fetchval("select to_regclass($1)", "public.project_informations"):
            statuses = await conn.fetch(
                """
                select project_status, count(*)
                from project_informations
                group by 1 order by 2 desc nulls last limit 20
                """
            )
            print("PROJECT_STATUS_DIST", [dict(r) for r in statuses])
    finally:
        await conn.close()

asyncio.run(main())
'''


def run(c, cmd: str, timeout: int = 90) -> str:
    chan = c.get_transport().open_session()
    chan.settimeout(timeout)
    chan.exec_command(cmd)
    chunks: list[bytes] = []
    deadline = time.time() + timeout
    while time.time() < deadline:
        if chan.recv_ready():
            chunks.append(chan.recv(65535))
        if chan.recv_stderr_ready():
            chunks.append(chan.recv_stderr(65535))
        if chan.exit_status_ready():
            while chan.recv_ready():
                chunks.append(chan.recv(65535))
            while chan.recv_stderr_ready():
                chunks.append(chan.recv_stderr(65535))
            break
        time.sleep(0.05)
    return b"".join(chunks).decode("utf-8", "replace")


def main() -> int:
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(HOST, username="root", password=PASSWORD, timeout=20)
    try:
        sftp = client.open_sftp()
        with sftp.file("/tmp/probe_estate_erp.py", "w") as f:
            f.write(REMOTE)
        sftp.close()
        out = run(
            client,
            "docker cp /tmp/probe_estate_erp.py api-dev:/tmp/probe_estate_erp.py && "
            "docker exec -w /app api-dev python /tmp/probe_estate_erp.py",
            timeout=120,
        )
        OUT.write_text(out, encoding="utf-8")
        print(out)
    finally:
        client.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())