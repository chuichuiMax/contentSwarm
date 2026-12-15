#!/usr/bin/env python3
from __future__ import annotations

import os
from pathlib import Path

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
REPO = Path(__file__).resolve().parents[2]
FILES = [
    "web/src/components/shared/ImageTapPreview.vue",
    "web/src/composables/useImageTapPreview.js",
    "web/src/views/admin/BuildingDetailView.vue",
    "web/src/views/admin/BuildingUnitFolderView.vue",
    "web/src/views/EncyclopediaShareView.vue",
]


def run(c, cmd: str, timeout=120) -> str:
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
        out = run(
            c,
            "test -f /srv/contentswarm/web/src/components/shared/ImageTapPreview.vue && echo OK_FILE && "
            "grep -c ImageTapPreview /srv/contentswarm/web/src/views/EncyclopediaShareView.vue",
            timeout=30,
        )
        print(out.strip())
        return 0 if "OK_FILE" in out and out.strip().split()[-1].isdigit() and int(out.strip().split()[-1]) >= 1 else 1
    finally:
        c.close()


if __name__ == "__main__":
    raise SystemExit(main())