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
    lines: list[str] = []
    try:
        cmds = [
            "docker logs web-dev --tail 30 2>&1",
            "grep -RIn '8080\\|5173\\|proxy_pass' /etc/nginx/sites-enabled /etc/nginx/conf.d 2>/dev/null | head -60",
            # check truncated vite client via local nginx and direct container
            "curl -sS -m 20 -o /tmp/vite_via_nginx.js -w 'nginx_vite %{http_code} size=%{size_download} clen=%{header_json}\\n' -D /tmp/vite_via_nginx.hdr http://127.0.0.1:8080/@vite/client; wc -c /tmp/vite_via_nginx.js; head -5 /tmp/vite_via_nginx.hdr",
            "curl -sS -m 20 -o /tmp/vite_direct.js -w 'direct_vite %{http_code} size=%{size_download}\\n' http://127.0.0.1:5173/@vite/client; wc -c /tmp/vite_direct.js",
            # restart web to clear bad vite state after bulk sync
            "cd /srv/contentswarm && docker compose --env-file .env restart web",
            "sleep 8",
            "docker ps --filter name=web-dev --format '{{.Names}} {{.Status}}'",
            "docker logs web-dev --tail 40 2>&1",
            # recheck assets
            "curl -sS -m 20 -o /tmp/vite2.js -w 'nginx_vite2 %{http_code} size=%{size_download}\\n' http://127.0.0.1:8080/@vite/client; wc -c /tmp/vite2.js",
            "curl -sS -m 20 -o /tmp/main2.js -w 'main2 %{http_code} size=%{size_download}\\n' http://127.0.0.1:8080/src/main.js",
            "curl -sS -m 20 -o /tmp/loginview.js -w 'LoginView %{http_code} size=%{size_download}\\n' 'http://127.0.0.1:8080/src/views/LoginView.vue'",
            "curl -sS -m 20 -o /dev/null -w 'login_page %{http_code} size=%{size_download}\\n' http://127.0.0.1:8080/login",
            # try compile critical modules via vite transform
            "curl -sS -m 30 -o /tmp/router2.js -w 'router %{http_code} size=%{size_download}\\n' 'http://127.0.0.1:5173/src/router/index.js'",
            "curl -sS -m 30 -o /tmp/App2.js -w 'App %{http_code} size=%{size_download}\\n' 'http://127.0.0.1:5173/src/App.vue'",
        ]
        for cmd in cmds:
            lines.append(f">>> {cmd}")
            try:
                lines.append(run(c, cmd, timeout=90))
            except Exception as exc:
                lines.append(f"ERR {exc}")
            lines.append("")
        text = "\n".join(lines)
        OUT.write_text(text, encoding="utf-8")
        print(text.encode("ascii", "replace").decode("ascii")[-6500:])
        return 0
    finally:
        c.close()


if __name__ == "__main__":
    raise SystemExit(main())
