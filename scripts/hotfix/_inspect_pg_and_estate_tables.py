#!/usr/bin/env python3
from __future__ import annotations

import os
import re
import time
from pathlib import Path

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
OUT = Path(__file__).resolve().with_suffix(".out.txt")

REMOTE = r'''
import asyncio, os, re, asyncpg

def mask(url: str) -> str:
    return re.sub(r":([^:@/]+)@", r":***@", url)

async def main():
    env = open("/app/.env", encoding="utf-8").read()
    keys = [
        "POSTGRES_URL", "POSTGRES_HOST", "POSTGRES_PORT", "POSTGRES_USER",
        "POSTGRES_PASSWORD", "POSTGRES_DB", "DATABASE_URL", "PGHOST", "PGPORT", "PGUSER", "PGPASSWORD", "PGDATABASE",
    ]
    vals = {}
    for k in keys:
        m = re.search(rf"^{k}=(.*)$", env, re.M)
        if m:
            vals[k] = m.group(1).strip().strip('"').strip("'")
    print("ENV_KEYS", sorted(vals.keys()))
    for k,v in vals.items():
        if "PASS" in k or "URL" in k:
            print(f"{k}={mask(v) if '://' in v else ('***len='+str(len(v)))}")
        else:
            print(f"{k}={v}")

    # also parse POSTGRES_URL parts
    url = (os.environ.get("POSTGRES_URL") or vals.get("POSTGRES_URL") or "").replace("postgresql+asyncpg://", "postgresql://")
    print("RUNTIME_POSTGRES_URL", mask(url))
    conn = await asyncpg.connect(url)
    try:
        print("NOW", await conn.fetchval("select now()"))
        print("DB", await conn.fetchval("select current_database()"))
        print("USER", await conn.fetchval("select current_user"))
        # find estate / community / 楼盘 related tables
        tables = await conn.fetch(
            """
            select table_name
            from information_schema.tables
            where table_schema='public' and table_type='BASE TABLE'
              and (
                table_name ilike '%estate%'
                or table_name ilike '%community%'
                or table_name ilike '%project%'
                or table_name ilike '%property%'
                or table_name ilike '%building%'
                or table_name ilike '%楼盘%'
                or table_name ilike '%site%'
              )
            order by table_name
            """
        )
        print("CANDIDATE_TABLES", [r["table_name"] for r in tables])
        all_tables = await conn.fetch(
            """
            select table_name from information_schema.tables
            where table_schema='public' and table_type='BASE TABLE'
            order by table_name
            """
        )
        print("ALL_TABLES_COUNT", len(all_tables))
        # grep comments / columns mentioning 楼盘
        cols = await conn.fetch(
            """
            select c.table_name, c.column_name, c.data_type, c.is_nullable, c.column_default
            from information_schema.columns c
            where c.table_schema='public'
              and (
                c.table_name ilike '%estate%'
                or c.table_name ilike '%community%'
                or c.column_name ilike '%estate%'
                or c.column_name ilike '%community%'
                or c.column_name ilike '%楼盘%'
                or c.column_name ilike '%project_name%'
              )
            order by c.table_name, c.ordinal_position
            """
        )
        print("MATCHED_COLS", len(cols))
        for r in cols[:200]:
            print("COL", dict(r))
    finally:
        await conn.close()

asyncio.run(main())
'''


def run(c, cmd, timeout=90):
    chan = c.get_transport().open_session()
    chan.settimeout(timeout)
    chan.exec_command(cmd)
    chunks = []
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
    else:
        chan.close()
        raise TimeoutError(cmd[:120])
    return b"".join(chunks).decode("utf-8", "replace")


def main() -> int:
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=PASSWORD, timeout=20)
    try:
        # host-level env (unmasked for user request; test env)
        env_dump = run(
            c,
            "grep -E '^(POSTGRES_|DATABASE_URL|PG)' /srv/contentswarm/.env | sed 's/\\r$//' ; "
            "docker inspect postgres --format '{{range .Config.Env}}{{println .}}{{end}}' | grep -E 'POSTGRES_|PG' ; "
            "docker port postgres 2>/dev/null; ss -lntp | grep 5432 || true",
            timeout=40,
        )
        sftp = c.open_sftp()
        with sftp.file("/tmp/_pg_estate.py", "w") as f:
            f.write(REMOTE)
        sftp.close()
        probe = run(
            c,
            "docker cp /tmp/_pg_estate.py api-dev:/tmp/_pg_estate.py && "
            "timeout 60 docker exec -w /app api-dev python /tmp/_pg_estate.py",
            timeout=90,
        )
        text = "===host env===\n" + env_dump + "\n===probe===\n" + probe
        OUT.write_text(text, encoding="utf-8")
        print(text.encode("utf-8", "replace").decode("utf-8", "replace")[-8000:])
        return 0
    finally:
        c.close()


if __name__ == "__main__":
    raise SystemExit(main())
