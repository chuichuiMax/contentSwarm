#!/usr/bin/env python3
from __future__ import annotations

import os
import time
from pathlib import Path

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
OUT = Path(__file__).resolve().with_suffix(".out.txt")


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
    lines = []
    try:
        lines.append(run(c, "cd /srv/contentswarm && docker compose --env-file .env restart api worker", timeout=120))
        for i in range(20):
            h = run(c, "curl -sS -m 5 -o /dev/null -w '%{http_code}' http://127.0.0.1:5050/api/system/health || true", timeout=20)
            lines.append(f"health[{i}]={h.strip()}")
            if h.strip() == "200":
                break
            time.sleep(3)
        # 401 expected without token; 500 would mean still broken
        api = run(
            c,
            "curl -sS -m 20 -o /tmp/matlib.json -w 'HTTP %{http_code}\\n' "
            "'http://127.0.0.1:8080/api/material-library/items?material_type=cover_template&page=1&page_size=100&sort=newest'; "
            "head -c 180 /tmp/matlib.json; echo; "
            "docker ps --filter name=postgres --format '{{.Names}} {{.Status}}'; "
            "df -h / | tail -1",
            timeout=40,
        )
        lines.append(api)
        # service check again
        svc = run(
            c,
            "timeout 60 docker exec -w /app api-dev python /tmp/_verify_matlib_service.py",
            timeout=90,
        )
        lines.append(svc)
        text = "\n".join(lines)
        OUT.write_text(text, encoding="utf-8")
        print(text.encode("ascii", "replace").decode("ascii")[-3500:])
        ok = "HTTP 401" in api and "HTTP 500" not in api and "SERVICE_OK" in svc
        return 0 if ok else 1
    finally:
        c.close()


if __name__ == "__main__":
    raise SystemExit(main())
