#!/usr/bin/env python3
from __future__ import annotations

import os
import time
from pathlib import Path

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"

REMOTE = r'''
import asyncio, os, json, asyncpg

async def main():
    url = os.environ["POSTGRES_URL"].replace("postgresql+asyncpg://", "postgresql://")
    conn = await asyncpg.connect(url)
    rows = await conn.fetch(
        """
        select project_status_id, project_status_name, count(*)::int as n
        from project_informations
        where status = 1
        group by 1, 2
        order by 1
        """
    )
    print(json.dumps([dict(r) for r in rows], ensure_ascii=False))
    await conn.close()

asyncio.run(main())
'''


def run(c, cmd, timeout=60):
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
    return b"".join(chunks).decode("utf-8", "replace")


def main():
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=PASSWORD, timeout=20)
    sftp = c.open_sftp()
    with sftp.file("/tmp/_probe_proj_status.py", "w") as f:
        f.write(REMOTE)
    sftp.close()
    out = run(
        c,
        "docker cp /tmp/_probe_proj_status.py api-dev:/tmp/_probe_proj_status.py && "
        "docker exec -w /app api-dev python /tmp/_probe_proj_status.py",
    )
    print(out)
    c.close()


if __name__ == "__main__":
    main()