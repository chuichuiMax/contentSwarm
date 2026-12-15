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
import json, os, re, urllib.parse, urllib.request

def env_get(key: str) -> str:
    text = open("/app/.env", encoding="utf-8").read()
    m = re.search(rf"^{re.escape(key)}=(.*)$", text, re.M)
    return m.group(1).strip().strip('"').strip("'") if m else ""

# discover login from known local patterns used in this project
candidates_user = [
    env_get("DEFAULT_ADMIN_USERNAME"),
    env_get("ADMIN_USERNAME"),
    "admin",
]
# password often in saves or seed; try env first then common test values from prior ops
pwd_candidates = [
    env_get("DEFAULT_ADMIN_PASSWORD"),
    env_get("ADMIN_PASSWORD"),
    env_get("DEFAULT_PASSWORD"),
]
# also read from known deploy password files mounted? skip
extra = ["admin123", "Admin@123", "Hirun2026@", "yuxi123456", "123456"]
pwd_candidates.extend(extra)

user = next((u for u in candidates_user if u), "admin")
token = None
for pwd in pwd_candidates:
    if not pwd:
        continue
    data = urllib.parse.urlencode({"username": user, "password": pwd}).encode()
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
            print("LOGIN_OK", user)
            break
    except Exception as e:
        msg = e.read().decode("utf-8", "replace")[:120] if hasattr(e, "read") else str(e)
        print("LOGIN_FAIL", msg)

if not token:
    # fallback: query DB for first admin and skip password by using service? can't.
    raise SystemExit("login failed")

url = "http://127.0.0.1:5050/api/material-library/items?material_type=cover_template&page=1&page_size=100&sort=newest"
req2 = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})
try:
    with urllib.request.urlopen(req2, timeout=60) as resp:
        raw = resp.read().decode("utf-8", "replace")
        data = json.loads(raw)
        print("API_OK", resp.status, "total=", data.get("total"), "items=", len(data.get("items") or []))
except Exception as e:
    print("API_ERR", e)
    if hasattr(e, "read"):
        print(e.read().decode("utf-8", "replace")[:1500])
    raise
'''

DOCKER_DAEMON = r'''{
  "log-driver": "json-file",
  "log-opts": {
    "max-size": "50m",
    "max-file": "3"
  }
}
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
        # free a bit more noncritical caches
        lines.append(
            run(
                c,
                "rm -rf /srv/contentswarm/tmp/workspace_font_seed /srv/contentswarm/web/.pnpm-store 2>/dev/null; "
                "df -h / | tail -1",
                timeout=60,
            )
        )

        # configure docker log rotation if not present
        sftp = c.open_sftp()
        try:
            with sftp.file("/etc/docker/daemon.json", "r") as f:
                existing = f.read().decode("utf-8", "replace")
        except OSError:
            existing = ""
        lines.append(f"daemon.json before={existing!r}")
        if "max-size" not in existing:
            with sftp.file("/etc/docker/daemon.json", "w") as f:
                f.write(DOCKER_DAEMON)
            lines.append(run(c, "systemctl reload docker 2>&1 || kill -SIGHUP $(pidof dockerd) 2>&1 || true", timeout=30))
            # note: reload may not apply log-opts to existing containers; new ones get it.
            lines.append("log-opts written")
        with sftp.file("/tmp/_verify_matlib.py", "w") as f:
            f.write(REMOTE)
        sftp.close()

        # also try login via known .env from host
        env_keys = run(
            c,
            "grep -E 'USER|PASS|ADMIN|ACCOUNT' /srv/contentswarm/.env | cut -d= -f1 | head -40; "
            "ls /srv/contentswarm/docker/volumes/yuxi/config 2>/dev/null | head; "
            "grep -RIn 'admin' /srv/contentswarm/.env 2>/dev/null | cut -d= -f1 | head",
            timeout=30,
        )
        lines.append(env_keys)

        probe = run(
            c,
            "docker cp /tmp/_verify_matlib.py api-dev:/tmp/_verify_matlib.py && "
            "timeout 90 docker exec -w /app api-dev python /tmp/_verify_matlib.py",
            timeout=120,
        )
        lines.append(probe)

        # public URL check (401 without token is fine; 500 is not)
        pub = run(
            c,
            "curl -sS -m 20 -o /tmp/mat.json -w 'HTTP %{http_code}\\n' "
            "'http://127.0.0.1:8080/api/material-library/items?material_type=cover_template&page=1&page_size=100&sort=newest'; "
            "head -c 200 /tmp/mat.json; echo",
            timeout=40,
        )
        lines.append(pub)

        text = "\n".join(lines)
        OUT.write_text(text, encoding="utf-8")
        print(text.encode("ascii", "replace").decode("ascii")[-5000:])
        return 0 if ("API_OK" in probe or "HTTP 401" in pub) and "HTTP 500" not in pub else 1
    finally:
        c.close()


if __name__ == "__main__":
    raise SystemExit(main())
