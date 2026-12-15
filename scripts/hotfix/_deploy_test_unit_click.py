#!/usr/bin/env python3
"""测试机 103.15：同步户型点击逻辑到 web-dev（Vite 热重载）。"""
from __future__ import annotations

import os
from pathlib import Path

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
REPO = Path(__file__).resolve().parents[2]
FILES = [
    "web/src/views/admin/BuildingDetailView.vue",
    "web/src/components/shared/ImageTapPreview.vue",
    "web/src/composables/useImageTapPreview.js",
]


def run(c: paramiko.SSHClient, cmd: str, timeout: int = 60) -> str:
    _, stdout, stderr = c.exec_command(cmd, timeout=timeout)
    return (stdout.read() + stderr.read()).decode("utf-8", "replace")


def main() -> int:
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=PASSWORD, timeout=20)
    try:
        sftp = c.open_sftp()
        for rel in FILES:
            local = REPO / rel
            remote = f"/srv/contentswarm/{rel.replace(chr(92), '/')}"
            run(c, f"mkdir -p '{Path(remote).parent.as_posix()}'", timeout=20)
            sftp.put(str(local), remote)
            print("PUT", rel)
        sftp.close()
        hits = run(
            c,
            "grep -c unit-click-gallery /srv/contentswarm/web/src/views/admin/BuildingDetailView.vue",
            timeout=20,
        ).strip()
        vite = run(
            c,
            "curl -sS -m 10 -o /dev/null -w '%{http_code}' http://127.0.0.1:5173/ || echo down",
            timeout=20,
        ).strip()
        print("unit-click-gallery lines:", hits)
        print("vite_5173:", vite)
        return 0 if hits.isdigit() and int(hits) >= 3 and vite in {"200", "304"} else 1
    finally:
        c.close()


if __name__ == "__main__":
    raise SystemExit(main())