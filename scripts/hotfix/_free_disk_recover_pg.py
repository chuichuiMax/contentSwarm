#!/usr/bin/env python3
from __future__ import annotations

import os
import time
from pathlib import Path

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
OUT = Path(__file__).resolve().with_suffix(".out.txt")


def run(c, cmd, timeout=180):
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
        cmds = [
            ("df -h / | tail -1", 20),
            # top space consumers (fast-ish)
            ("du -xh /var/lib/docker --max-depth=2 2>/dev/null | sort -hr | head -25", 120),
            ("du -xh /srv/contentswarm --max-depth=2 2>/dev/null | sort -hr | head -25", 120),
            ("du -xh /tmp /var/log /root --max-depth=1 2>/dev/null | sort -hr | head -20", 60),
            # truncate fat docker json logs (safe)
            (
                "find /var/lib/docker/containers -name '*-json.log' -size +50M -printf '%p %s\\n' 2>/dev/null | head -30; "
                "find /var/lib/docker/containers -name '*-json.log' -size +20M -exec truncate -s 0 {} \\; -print | head -40",
                90,
            ),
            # journal vacuum
            ("journalctl --vacuum-size=100M 2>&1 | tail -10", 60),
            # apt / tmp cleanup
            ("rm -rf /tmp/* /var/tmp/* 2>/dev/null; apt-get clean 2>&1 | tail -5; df -h / | tail -1", 60),
            # docker prune unused images/build cache (keep running containers/volumes)
            (
                "docker container prune -f 2>&1 | tail -5; "
                "docker image prune -af 2>&1 | tail -10; "
                "docker builder prune -af 2>&1 | tail -10; "
                "df -h / | tail -1",
                300,
            ),
            # node_modules caches / vite caches under contentswarm if huge
            (
                "du -xh /srv/contentswarm/web/node_modules/.vite /srv/contentswarm/docker/volumes 2>/dev/null | sort -hr | head -20; "
                "find /srv/contentswarm -type d -name '.vite' 2>/dev/null | head; "
                "find /srv/contentswarm -type d -name '__pycache__' 2>/dev/null | head",
                90,
            ),
        ]
        for cmd, timeout in cmds:
            lines.append(f">>> {cmd}")
            try:
                lines.append(run(c, cmd, timeout=timeout))
            except Exception as exc:
                lines.append(f"ERR {exc}")
            lines.append("")

        # after free space, restart postgres
        lines.append(">>> restart postgres")
        lines.append(run(c, "cd /srv/contentswarm && docker compose --env-file .env up -d postgres", timeout=120))
        for i in range(30):
            ready = run(c, "docker exec postgres pg_isready -U postgres 2>&1 || true", timeout=20)
            lines.append(f"ready[{i}] {ready.strip()}")
            if "accepting connections" in ready:
                break
            time.sleep(5)

        status = run(
            c,
            "df -h / | tail -1; docker ps --filter name=postgres --format '{{.Names}} {{.Status}}'; "
            "docker exec postgres psql -U postgres -c 'select 1 as ok, now();' 2>&1 | tail -15",
            timeout=40,
        )
        lines.append("===final===")
        lines.append(status)

        text = "\n".join(lines)
        OUT.write_text(text, encoding="utf-8")
        print(text.encode("ascii", "replace").decode("ascii")[-7500:])
        return 0 if "accepting connections" in text else 1
    finally:
        c.close()


if __name__ == "__main__":
    raise SystemExit(main())
