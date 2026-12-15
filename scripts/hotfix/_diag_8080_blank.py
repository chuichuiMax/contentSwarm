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
        cmds = [
            "docker ps --format '{{.Names}}\t{{.Status}}\t{{.Ports}}' | sort",
            "cd /srv/contentswarm && docker compose --env-file .env ps",
            "curl -sS -m 10 -o /tmp/root.html -w 'HTTP %{http_code} bytes %{size_download} ctype %{content_type}\\n' http://127.0.0.1:8080/ || true",
            "curl -sS -m 10 -o /tmp/login.html -w 'HTTP %{http_code} bytes %{size_download} ctype %{content_type}\\n' http://127.0.0.1:8080/login || true",
            "head -c 800 /tmp/root.html; echo; echo '---'; head -c 800 /tmp/login.html; echo",
            "curl -sS -m 10 -o /dev/null -w 'API %{http_code}\\n' http://127.0.0.1:5050/api/system/health || true",
            "docker logs web-dev --tail 80 2>&1 || true",
            "docker logs api-dev --tail 40 2>&1 || true",
            "ss -lntp | grep -E ':8080|:5050|:80 ' || true",
            "ls -la /srv/contentswarm/web/src/main.* /srv/contentswarm/web/index.html 2>&1 | head",
        ]
        for cmd in cmds:
            lines.append(f">>> {cmd}")
            try:
                lines.append(run(c, cmd, timeout=60))
            except Exception as exc:
                lines.append(f"ERR {exc}")
            lines.append("")
        text = "\n".join(lines)
        OUT.write_text(text, encoding="utf-8")
        print(text[-6000:])
        return 0
    finally:
        c.close()


if __name__ == "__main__":
    raise SystemExit(main())
