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
from sqlalchemy import select, text
from yuxi.storage.postgres.manager import pg_manager
from yuxi.storage.postgres.models_business import User
from yuxi.services.material_library_service import list_material_items

async def main():
    async with pg_manager.get_async_session_context() as db:
        cols = (await db.execute(text(
            "select column_name from information_schema.columns where table_name='users' order by ordinal_position"
        ))).scalars().all()
        print("USER_COLS", cols[:30])
        user = (await db.execute(select(User).where(User.is_deleted == 0).limit(1))).scalar_one()
        print("AS_USER", getattr(user, "username", None), getattr(user, "role", None), getattr(user, "uid", None))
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
        with sftp.file("/tmp/_verify_matlib_service.py", "w") as f:
            f.write(REMOTE)
        sftp.close()
        out = run(
            c,
            "docker cp /tmp/_verify_matlib_service.py api-dev:/tmp/_verify_matlib_service.py && "
            "timeout 90 docker exec -w /app api-dev python /tmp/_verify_matlib_service.py",
            timeout=120,
        )
        OUT.write_text(out, encoding="utf-8")
        print(out.encode("ascii", "replace").decode("ascii")[-3000:])
        return 0 if "SERVICE_OK" in out else 1
    finally:
        c.close()


if __name__ == "__main__":
    raise SystemExit(main())
