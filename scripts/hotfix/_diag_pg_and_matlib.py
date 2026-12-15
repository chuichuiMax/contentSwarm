#!/usr/bin/env python3
from __future__ import annotations

import os
import time
from pathlib import Path

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
OUT = Path(__file__).resolve().with_suffix(".out.txt")


def run(c, cmd, timeout=45):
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
        for cmd in [
            "docker ps -a --filter name=postgres --format '{{.Names}} {{.Status}}'",
            "docker exec postgres pg_isready -U postgres 2>&1 || true",
            "docker logs postgres --tail 30 2>&1",
            "docker logs api-dev --tail 200 2>&1 | grep -E 'material-library/items|Internal Server|Traceback|CannotConnect|ERROR' | tail -60",
            # find admin password key names without values
            "grep -E '^[A-Z0-9_]*(USER|PASS|ADMIN|ACCOUNT)' /srv/contentswarm/.env | cut -d= -f1",
            # quick health
            "curl -sS -m 10 -o /dev/null -w 'health %{http_code}\\n' http://127.0.0.1:5050/api/system/health",
            # direct DB via docker
            "docker exec postgres psql -U postgres -d yuxi -c \"select count(*) from material_library_items where material_type='cover_template';\" 2>&1 | tail -20",
            "docker exec postgres psql -U postgres -c '\\l' 2>&1 | head -30",
        ]:
            lines.append(f">>> {cmd}")
            try:
                lines.append(run(c, cmd, timeout=40))
            except Exception as exc:
                lines.append(f"ERR {exc}")
            lines.append("")
        text = "\n".join(lines)
        OUT.write_text(text, encoding="utf-8")
        print(text.encode("ascii", "replace").decode("ascii")[-7000:])
        return 0
    finally:
        c.close()


if __name__ == "__main__":
    raise SystemExit(main())
