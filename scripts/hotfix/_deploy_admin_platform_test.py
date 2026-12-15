#!/usr/bin/env python3
"""同步 AI 后台三页面（楼盘管理 / 鸿扬百科 / 整体产品方案）到测试环境。"""
from __future__ import annotations

import os
import time
from pathlib import Path

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
REPO = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().with_suffix(".out.txt")

REL_PATHS = [
    "web/src/layouts/AppLayout.vue",
    "web/src/router/index.js",
    "web/src/constants/adminPlatformNav.js",
    "web/src/data/adminPlatformSeed.js",
    "web/src/utils/adminPlatformStore.js",
    "web/src/views/admin/BuildingManageView.vue",
    "web/src/views/admin/BuildingDetailView.vue",
    "web/src/views/admin/BuildingSweepPanel.vue",
    "web/src/views/admin/HongyangEncyclopediaView.vue",
    "web/src/views/admin/ProductSolutionView.vue",
]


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
    return b"".join(chunks).decode("utf-8", "replace")


def main() -> int:
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(HOST, username="root", password=PASSWORD, timeout=20)
    lines: list[str] = []
    try:
        sftp = client.open_sftp()
        run(client, "mkdir -p /srv/contentswarm/web/src/views/admin /srv/contentswarm/web/src/constants /srv/contentswarm/web/src/data /srv/contentswarm/web/src/utils")
        for rel in REL_PATHS:
            local = REPO / rel
            remote = f"/srv/contentswarm/{rel.replace(chr(92), '/')}"
            sftp.put(str(local), remote)
            lines.append(f"OK {rel}")
        sftp.close()

        run(client, "cd /srv/contentswarm && docker compose --env-file .env restart web 2>/dev/null || docker restart web-dev", timeout=90)
        time.sleep(8)
        health = run(client, "curl -sS -m 15 -o /dev/null -w '%{http_code}' http://127.0.0.1:5173/ || echo FAIL")
        routes = run(
            client,
            "grep -c admin-platform /srv/contentswarm/web/src/router/index.js; "
            "test -f /srv/contentswarm/web/src/views/admin/BuildingManageView.vue && echo HAS_BUILDINGS",
            timeout=30,
        )
        lines.append(f"web_http={health.strip()}")
        lines.append(routes)
        text = "\n".join(lines)
        OUT.write_text(text, encoding="utf-8")
        print(text)
        return 0 if "HAS_BUILDINGS" in routes and health.strip() in {"200", "304"} else 1
    finally:
        client.close()


if __name__ == "__main__":
    raise SystemExit(main())