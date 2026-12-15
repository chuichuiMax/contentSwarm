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
            "docker ps --filter name=web-dev --format '{{.Names}} {{.Status}}'",
            "docker logs web-dev --tail 120 2>&1 | tail -120",
            "curl -sS -m 15 -o /tmp/main.js -w 'main %{http_code} %{size_download}\\n' http://127.0.0.1:8080/src/main.js",
            "head -c 400 /tmp/main.js; echo",
            "curl -sS -m 15 -o /tmp/vite.js -w 'vite %{http_code} %{size_download}\\n' http://127.0.0.1:8080/@vite/client",
            "curl -sS -m 20 -o /tmp/router.js -w 'router %{http_code} %{size_download}\\n' 'http://127.0.0.1:8080/src/router/index.js'",
            "curl -sS -m 20 -o /tmp/App.vue -w 'App %{http_code} %{size_download}\\n' 'http://127.0.0.1:8080/src/App.vue'",
            "curl -sS -m 20 -o /tmp/Login.vue -w 'Login %{http_code} %{size_download}\\n' 'http://127.0.0.1:8080/src/views/LoginView.vue' || true",
            "ls /srv/contentswarm/web/src/views | head -40",
            "cd /srv/contentswarm && docker compose --env-file .env ps web 2>&1 || docker compose --env-file .env ps 2>&1 | head -40",
            # syntax/import scan of recently changed frontend files
            "find /srv/contentswarm/web/src -name '*.vue' -o -name '*.js' | xargs grep -l 'undefined' 2>/dev/null | head -5 || true",
            "nginx -T 2>/dev/null | grep -E 'listen 8080|proxy_pass|server_name' | head -40 || cat /etc/nginx/sites-enabled/* 2>/dev/null | head -80",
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
        print(text[-7000:])
        return 0
    finally:
        c.close()


if __name__ == "__main__":
    raise SystemExit(main())
