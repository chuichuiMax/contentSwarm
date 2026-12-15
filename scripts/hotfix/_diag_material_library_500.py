#!/usr/bin/env python3
from __future__ import annotations

import os
import time
from pathlib import Path

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
OUT = Path(__file__).resolve().with_suffix(".out.txt")
URL = (
    "http://127.0.0.1:5050/api/material-library/items"
    "?material_type=cover_template&page=1&page_size=100&sort=newest"
)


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
    lines: list[str] = []
    try:
        # unauthenticated probe + with admin token if available from .env
        cmds = [
            f"curl -sS -m 20 -w '\\nHTTP %{{http_code}}\\n' '{URL}' | tail -40",
            "grep -E 'ADMIN|USERNAME|PASSWORD|TEST_USER' /srv/contentswarm/.env | sed 's/=.*/=***/' | head -20",
            "docker logs api-dev --tail 120 2>&1 | tail -120",
        ]
        for cmd in cmds:
            lines.append(f">>> {cmd}")
            try:
                lines.append(run(c, cmd, timeout=60))
            except Exception as exc:
                lines.append(f"ERR {exc}")
            lines.append("")

        # login and retry with token
        login_script = r'''
import os, re, json, urllib.request
env = open("/app/.env", encoding="utf-8").read()
def get(k):
    m = re.search(rf"^{k}=(.*)$", env, re.M)
    return (m.group(1).strip().strip('"').strip("'") if m else "")
user = get("DEFAULT_ADMIN_USERNAME") or get("ADMIN_USERNAME") or "admin"
pwd = get("DEFAULT_ADMIN_PASSWORD") or get("ADMIN_PASSWORD") or ""
print("USER", user, "PWD_LEN", len(pwd))
req = urllib.request.Request(
    "http://127.0.0.1:5050/api/auth/token",
    data=urllib.parse.urlencode({"username": user, "password": pwd}).encode(),
    headers={"Content-Type": "application/x-www-form-urlencoded"},
    method="POST",
)
import urllib.parse
try:
    with urllib.request.urlopen(req, timeout=20) as resp:
        body = json.loads(resp.read().decode())
        token = body.get("access_token") or body.get("token")
        print("TOKEN", bool(token))
except Exception as e:
    print("LOGIN_ERR", e)
    raise
url = "http://127.0.0.1:5050/api/material-library/items?material_type=cover_template&page=1&page_size=100&sort=newest"
req2 = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})
try:
    with urllib.request.urlopen(req2, timeout=30) as resp:
        data = resp.read().decode("utf-8", "replace")
        print("OK", resp.status, data[:800])
except Exception as e:
    print("API_ERR", type(e).__name__, e)
    if hasattr(e, "read"):
        print(e.read().decode("utf-8", "replace")[:1500])
'''
        sftp = c.open_sftp()
        with sftp.file("/tmp/_matlib_probe.py", "w") as f:
            f.write(login_script)
        sftp.close()
        probe = run(
            c,
            "docker cp /tmp/_matlib_probe.py api-dev:/tmp/_matlib_probe.py && "
            "timeout 60 docker exec -w /app api-dev python /tmp/_matlib_probe.py",
            timeout=90,
        )
        lines.append("===probe===")
        lines.append(probe)
        # grab traceback after probe
        lines.append("===logs after===")
        lines.append(run(c, "docker logs api-dev --tail 80 2>&1 | tail -80"))

        text = "\n".join(lines)
        OUT.write_text(text, encoding="utf-8")
        print(text.encode("ascii", "replace").decode("ascii")[-7000:])
        return 0
    finally:
        c.close()


if __name__ == "__main__":
    raise SystemExit(main())
