#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import time
from pathlib import Path

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
OUT = Path(__file__).resolve().with_suffix(".out.txt")

DAEMON = {
    "registry-mirrors": [
        "https://docker.m.daocloud.io",
        "https://mirror.ccs.tencentyun.com",
    ],
    "log-driver": "json-file",
    "log-opts": {
        "max-size": "50m",
        "max-file": "3",
    },
}

REMOTE = r'''
import json, os, re, urllib.parse, urllib.request

def env_get(key: str) -> str:
    text = open("/app/.env", encoding="utf-8").read()
    m = re.search(rf"^{re.escape(key)}=(.*)$", text, re.M)
    if not m:
        return ""
    return m.group(1).strip().strip('"').strip("'")

user = env_get("YUXI_SUPER_ADMIN_NAME") or "admin"
pwd = env_get("YUXI_SUPER_ADMIN_PASSWORD")
print("USER", user, "PWD_LEN", len(pwd))
if not pwd:
    raise SystemExit("no YUXI_SUPER_ADMIN_PASSWORD")

data = urllib.parse.urlencode({"username": user, "password": pwd}).encode()
req = urllib.request.Request(
    "http://127.0.0.1:5050/api/auth/token",
    data=data,
    headers={"Content-Type": "application/x-www-form-urlencoded"},
    method="POST",
)
with urllib.request.urlopen(req, timeout=20) as resp:
    body = json.loads(resp.read().decode())
    token = body.get("access_token") or body.get("token")
    print("LOGIN_OK", bool(token))

url = "http://127.0.0.1:5050/api/material-library/items?material_type=cover_template&page=1&page_size=100&sort=newest"
req2 = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})
with urllib.request.urlopen(req2, timeout=60) as resp:
    payload = json.loads(resp.read().decode())
    print("API_OK", resp.status, "total=", payload.get("total"), "items=", len(payload.get("items") or []))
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
    lines = []
    try:
        sftp = c.open_sftp()
        with sftp.file("/etc/docker/daemon.json", "w") as f:
            f.write(json.dumps(DAEMON, indent=2) + "\n")
        with sftp.file("/tmp/_verify_matlib2.py", "w") as f:
            f.write(REMOTE)
        sftp.close()
        lines.append(run(c, "cat /etc/docker/daemon.json"))
        # do NOT restart docker now; log-opts apply to new containers. avoid disruption.
        lines.append(
            run(
                c,
                "docker cp /tmp/_verify_matlib2.py api-dev:/tmp/_verify_matlib2.py && "
                "timeout 90 docker exec -w /app api-dev python /tmp/_verify_matlib2.py",
                timeout=120,
            )
        )
        lines.append(run(c, "docker ps --filter name=postgres --format '{{.Names}} {{.Status}}'; df -h / | tail -1"))
        text = "\n".join(lines)
        OUT.write_text(text, encoding="utf-8")
        print(text.encode("ascii", "replace").decode("ascii")[-3000:])
        return 0 if "API_OK" in text else 1
    finally:
        c.close()


if __name__ == "__main__":
    raise SystemExit(main())
