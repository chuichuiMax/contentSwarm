#!/usr/bin/env python3
from __future__ import annotations

import os
from pathlib import Path

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
REPO = Path(__file__).resolve().parents[2]
FILES = [
    "backend/package/yuxi/services/encyclopedia_recognize_service.py",
    "backend/package/yuxi/storage/postgres/models_content.py",
    "backend/server/routers/encyclopedia_router.py",
    "web/src/views/admin/BuildingUnitFolderView.vue",
    "web/src/views/admin/BuildingUnitGalleryView.vue",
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
            if rel.startswith("backend/package/"):
                container = "/app/package/" + rel[len("backend/package/") :].replace("\\", "/")
                run(c, f"docker cp '{remote}' api-dev:{container}", timeout=30)
            elif rel.startswith("backend/server/"):
                container = "/app/server/" + rel[len("backend/server/") :].replace("\\", "/")
                run(c, f"docker cp '{remote}' api-dev:{container}", timeout=30)
            print("PUT", rel)
        sftp.close()
        print(run(c, "cd /srv/contentswarm && docker compose --env-file .env restart api", timeout=120))
        unit = run(
            c,
            "docker exec -w /app api-dev python -c \""
            "from yuxi.services.encyclopedia_recognize_service import prepare_share_outline; "
            "o=prepare_share_outline('t',[],[{'title':'a','url':'/public/images/u/x.jpg'}]); "
            "assert o['sheets']; print('UNIT_OK')\"",
            timeout=60,
        )
        print(unit)
        return 0 if "UNIT_OK" in unit else 1
    finally:
        c.close()


if __name__ == "__main__":
    raise SystemExit(main())