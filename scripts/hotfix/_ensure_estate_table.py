#!/usr/bin/env python3
from __future__ import annotations

import os
import time
from pathlib import Path

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
OUT = Path(__file__).resolve().with_suffix(".out.txt")

REMOTE = r'''
import asyncio
from sqlalchemy import text
from yuxi.storage.postgres.manager import pg_manager
from yuxi.storage.postgres.models_content import EstateBuilding  # noqa: F401

async def main():
    await pg_manager.create_business_tables()
    async with pg_manager.get_async_session_context() as db:
        exists = await db.scalar(text("select to_regclass('public.estate_buildings')"))
        print("TABLE", exists)
        rows = await db.execute(text(
            "select column_name, data_type from information_schema.columns "
            "where table_name='estate_buildings' order by ordinal_position"
        ))
        for name, dtype in rows.all():
            print("COL", name, dtype)

asyncio.run(main())
'''


def run(c, cmd, timeout=120):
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
        sftp = c.open_sftp()
        with sftp.file("/tmp/_ensure_estate_table.py", "w") as f:
            f.write(REMOTE)
        sftp.close()
        out = run(
            c,
            "docker cp /tmp/_ensure_estate_table.py api-dev:/tmp/_ensure_estate_table.py && "
            "timeout 90 docker exec -w /app api-dev python /tmp/_ensure_estate_table.py",
            timeout=120,
        )
        OUT.write_text(out, encoding="utf-8")
        print(out.encode("ascii", "replace").decode("ascii"))
        return 0 if "TABLE estate_buildings" in out or "TABLE estate_buildings" in out.replace(" ", "") or "estate_buildings" in out else 1
    finally:
        c.close()


if __name__ == "__main__":
    raise SystemExit(main())
