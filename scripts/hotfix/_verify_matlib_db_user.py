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
import asyncio, json, os, urllib.parse, urllib.request
import asyncpg

async def main():
    url = (os.environ.get("POSTGRES_URL") or "").replace("postgresql+asyncpg://", "postgresql://")
    conn = await asyncpg.connect(url)
    try:
        rows = await conn.fetch(
            """
            select uid, username, user_id, role, is_deleted
            from users
            where is_deleted = 0
            order by case when role in ('superadmin','admin') then 0 else 1 end, username
            limit 20
            """
        )
        print("USERS")
        for r in rows:
            print(dict(r))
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
        sftp = c.open_sftp()
        with sftp.file("/tmp/_users.py", "w") as f:
            f.write(REMOTE)
        sftp.close()
        out = run(
            c,
            "docker cp /tmp/_users.py api-dev:/tmp/_users.py && "
            "timeout 60 docker exec -w /app api-dev python /tmp/_users.py",
            timeout=90,
        )
        # also try calling list endpoint via internal service with a forged session? no.
        # Direct SQL path through service function would need app context.
        # Instead: invoke the service inside api-dev with a loaded user from DB.
        service_probe = r'''
import asyncio, json
from sqlalchemy import select
from yuxi.storage.postgres.manager import pg_manager
from yuxi.storage.postgres.models import User
from yuxi.services.material_library_service import list_material_items

async def main():
    async with pg_manager.get_async_session_context() as db:
        user = (await db.execute(select(User).where(User.is_deleted == 0).order_by(User.id.asc()).limit(1))).scalar_one()
        print("AS_USER", user.username, user.role)
        result = await list_material_items(
            db,
            user,
            material_type="cover_template",
            category=None,
            status=None,
            query=None,
            page=1,
            page_size=100,
            sort="newest",
        )
        print("SERVICE_OK", "total=", result.get("total"), "items=", len(result.get("items") or []))

asyncio.run(main())
'''
        sftp = c.open_sftp()
        with sftp.file("/tmp/_svc_matlib.py", "w") as f:
            f.write(service_probe)
        sftp.close()
        svc = run(
            c,
            "docker cp /tmp/_svc_matlib.py api-dev:/tmp/_svc_matlib.py && "
            "timeout 90 docker exec -w /app api-dev python /tmp/_svc_matlib.py",
            timeout=120,
        )
        text = out + "\n===service===\n" + svc
        OUT.write_text(text, encoding="utf-8")
        print(text.encode("ascii", "replace").decode("ascii")[-4000:])
        return 0 if "SERVICE_OK" in svc else 1
    finally:
        c.close()


if __name__ == "__main__":
    raise SystemExit(main())
