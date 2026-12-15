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
            "cat /etc/nginx/conf.d/contentswarm-dev-proxy.conf",
            # compare local vs public IP from the server itself
            "curl -sS -m 20 -o /tmp/v_local.js -w 'local %{http_code} %{size_download}\\n' http://127.0.0.1:8080/@vite/client; wc -c /tmp/v_local.js",
            "curl -sS -m 20 -o /tmp/v_pub.js -w 'public %{http_code} %{size_download}\\n' http://124.232.148.28:8080/@vite/client; wc -c /tmp/v_pub.js",
            "curl -sS -m 20 -o /tmp/v_lan.js -w 'lan %{http_code} %{size_download}\\n' http://172.16.103.15:8080/@vite/client; wc -c /tmp/v_lan.js",
            "iptables -L -n -v 2>/dev/null | head -40; iptables -t nat -L -n -v 2>/dev/null | head -40",
            "sysctl net.ipv4.tcp_rmem net.core.rmem_max 2>/dev/null | head",
            # nginx error log for truncated upstream
            "tail -50 /var/log/nginx/error.log 2>/dev/null; tail -20 /var/log/nginx/access.log 2>/dev/null",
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
        print(text.encode("ascii", "replace").decode("ascii")[-7000:])
        return 0
    finally:
        c.close()


if __name__ == "__main__":
    raise SystemExit(main())
