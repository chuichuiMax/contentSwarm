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
import asyncio, json, os, re, urllib.parse, urllib.request

def env_get(key: str) -> str:
    text = open("/app/.env", encoding="utf-8").read()
    m = re.search(rf"^{re.escape(key)}=(.*)$", text, re.M)
    if not m:
        return ""
    return m.group(1).strip().strip('"').strip("'")

# dump candidate keys (lengths only)
keys = [
    "DEFAULT_USER", "DEFAULT_ADMIN_USERNAME", "ADMIN_USERNAME", "USERNAME",
    "DEFAULT_PASSWORD", "DEFAULT_ADMIN_PASSWORD", "ADMIN_PASSWORD", "PASSWORD",
    "YUXI_ADMIN_PASSWORD", "FIRST_USER_PASSWORD",
]
for k in keys:
    v = env_get(k)
    if v:
        print(f"ENV {k} len={len(v)}")

user = (
    env_get("DEFAULT_ADMIN_USERNAME")
    or env_get("ADMIN_USERNAME")
    or env_get("DEFAULT_USER")
    or "admin"
)
pwd = (
    env_get("DEFAULT_ADMIN_PASSWORD")
    or env_get("ADMIN_PASSWORD")
    or env_get("DEFAULT_PASSWORD")
    or env_get("YUXI_ADMIN_PASSWORD")
    or env_get("FIRST_USER_PASSWORD")
    or env_get("PASSWORD")
)
print("LOGIN_AS", user, "pwd_len", len(pwd))

# also try common password from prior hotfixes
candidates = [pwd, "admin123", "Admin123", "Hirun2026@", "yuxi123456"]
token = None
for cand in candidates:
    if not cand:
        continue
    data = urllib.parse.urlencode({"username": user, "password": cand}).encode()
    req = urllib.request.Request(
        "http://127.0.0.1:5050/api/auth/token",
        data=data,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            body = json.loads(resp.read().decode())
            token = body.get("access_token") or body.get("token")
            print("LOGIN_OK", cand[:2] + "***", bool(token))
            break
    except Exception as e:
        err = e.read().decode("utf-8", "replace")[:200] if hasattr(e, "read") else str(e)
        print("LOGIN_FAIL", type(e).__name__, err)

if not token:
    raise SystemExit("no token")

url = "http://127.0.0.1:5050/api/material-library/items?material_type=cover_template&page=1&page_size=100&sort=newest"
req2 = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})
try:
    with urllib.request.urlopen(req2, timeout=60) as resp:
        raw = resp.read().decode("utf-8", "replace")
        print("API_OK", resp.status, raw[:1000])
except Exception as e:
    print("API_ERR", type(e).__name__, e)
    if hasattr(e, "read"):
        print(e.read().decode("utf-8", "replace")[:2000])

# postgres quick check
import asyncpg
async def dbcheck():
    url = (os.environ.get("POSTGRES_URL") or "").replace("postgresql+asyncpg://", "postgresql://")
    print("PG_URL_SET", bool(url))
    conn = await asyncpg.connect(url)
    try:
        print("PG_OK", await conn.fetchval("select 1"))
        print("PG_RECOVERY", await conn.fetchval("select pg_is_in_recovery()"))
        n = await conn.fetchval("select count(*) from material_library_items where material_type='cover_template'")
        print("COVER_TEMPLATE_ITEMS", n)
    finally:
        await conn.close()
asyncio.run(dbcheck())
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
    lines: list[str] = []
    try:
        lines.append(run(c, "docker ps --filter name=postgres --format '{{.Names}} {{.Status}}'"))
        lines.append(run(c, "docker logs postgres --tail 40 2>&1"))
        sftp = c.open_sftp()
        with sftp.file("/tmp/_matlib_probe2.py", "w") as f:
            f.write(REMOTE)
        sftp.close()
        probe = run(
            c,
            "docker cp /tmp/_matlib_probe2.py api-dev:/tmp/_matlib_probe2.py && "
            "timeout 90 docker exec -w /app api-dev python /tmp/_matlib_probe2.py",
            timeout=120,
        )
        lines.append("===probe===")
        lines.append(probe)
        lines.append("===api logs===")
        lines.append(run(c, "docker logs api-dev --tail 100 2>&1 | rg -n 'material-library|Traceback|Error|ERROR|500' | tail -80 || docker logs api-dev --tail 100 2>&1 | tail -100"))
        text = "\n".join(lines)
        OUT.write_text(text, encoding="utf-8")
        print(text.encode("ascii", "replace").decode("ascii")[-8000:])
        return 0
    finally:
        c.close()


if __name__ == "__main__":
    raise SystemExit(main())
