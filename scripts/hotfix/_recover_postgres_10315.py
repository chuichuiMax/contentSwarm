#!/usr/bin/env python3
from __future__ import annotations

import os
import time
from pathlib import Path

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
OUT = Path(__file__).resolve().with_suffix(".out.txt")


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
        for cmd, timeout in [
            ("df -h / /var/lib/docker 2>&1 | head -20", 30),
            ("free -h | head -5", 20),
            ("docker inspect postgres --format '{{.State.Status}} {{.State.Health.Status}} OOM={{.State.OOMKilled}} Exit={{.State.ExitCode}} Started={{.State.StartedAt}}'", 30),
            # non-blocking peek at recent postgres log via docker JSON log file size
            ("ls -lah /var/lib/docker/containers/$(docker inspect -f '{{.Id}}' postgres)/ 2>&1 | head -20", 30),
            # try restart
            ("cd /srv/contentswarm && docker compose --env-file .env restart postgres", 120),
        ]:
            lines.append(f">>> {cmd}")
            try:
                lines.append(run(c, cmd, timeout=timeout))
            except Exception as exc:
                lines.append(f"ERR {exc}")
            lines.append("")

        # wait for ready
        for i in range(24):
            ready = run(c, "docker exec postgres pg_isready -U postgres 2>&1 || true", timeout=20)
            lines.append(f"ready[{i}] {ready.strip()}")
            if "accepting connections" in ready and "rejecting" not in ready:
                break
            time.sleep(5)

        status = run(
            c,
            "docker ps --filter name=postgres --format '{{.Names}} {{.Status}}'; "
            "docker exec postgres psql -U postgres -c 'select now(), pg_is_in_recovery();' 2>&1 | tail -20",
            timeout=40,
        )
        lines.append("===status===")
        lines.append(status)

        # retest API health path that needs DB? system health may not need DB.
        # try material library unauth (expect 401 if DB up for auth middleware maybe)
        api = run(
            c,
            "curl -sS -m 15 -w '\\nHTTP %{http_code}\\n' "
            "'http://127.0.0.1:5050/api/material-library/items?material_type=cover_template&page=1&page_size=100&sort=newest' | tail -20",
            timeout=40,
        )
        lines.append("===api===")
        lines.append(api)

        # api logs for CannotConnect
        logs = run(
            c,
            "docker logs api-dev --tail 30 2>&1 | tail -30",
            timeout=40,
        )
        lines.append("===api logs===")
        lines.append(logs)

        text = "\n".join(lines)
        OUT.write_text(text, encoding="utf-8")
        print(text.encode("ascii", "replace").decode("ascii")[-6500:])
        return 0 if "accepting connections" in text else 1
    finally:
        c.close()


if __name__ == "__main__":
    raise SystemExit(main())
