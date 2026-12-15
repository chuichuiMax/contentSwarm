#!/usr/bin/env python3
from __future__ import annotations

import os
from pathlib import Path

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
ROOT = Path(r"c:\hirunAI\cowxiao\contentSwarm")
FILES = {
    ROOT / "backend/package/yuxi/services/encyclopedia_recognize_service.py": "/srv/contentswarm/backend/package/yuxi/services/encyclopedia_recognize_service.py",
    ROOT / "backend/package/yuxi/storage/postgres/models_content.py": "/srv/contentswarm/backend/package/yuxi/storage/postgres/models_content.py",
    ROOT / "backend/server/routers/encyclopedia_router.py": "/srv/contentswarm/backend/server/routers/encyclopedia_router.py",
    ROOT / "backend/server/routers/mp_router.py": "/srv/contentswarm/backend/server/routers/mp_router.py",
    ROOT / "web/src/views/admin/EncyclopediaOutlineView.vue": "/srv/contentswarm/web/src/views/admin/EncyclopediaOutlineView.vue",
    ROOT / "web/src/views/EncyclopediaShareView.vue": "/srv/contentswarm/web/src/views/EncyclopediaShareView.vue",
}
CHECK = r"""
from yuxi.services.encyclopedia_recognize_service import prepare_share_outline, render_encyclopedia_share_page
url = "/public/encyclopedia/file-1/1.png"
outline = prepare_share_outline("material", [], [{"title": "paint", "url": url}])
assert outline["sheets"] == [{"title": "paint", "url": url}]
page = render_encyclopedia_share_page(outline)
assert 'src="' + url + '"' in page
try:
    prepare_share_outline("material", [], [{"title": "paint", "url": "https://example.com/a.png"}])
    raise SystemExit("external url accepted")
except ValueError:
    pass
print("ok")
"""


def main() -> None:
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(HOST, username="root", password=PASSWORD, timeout=20)
    sftp = client.open_sftp()
    for local, remote in FILES.items():
        sftp.put(str(local), remote)
    with sftp.file("/tmp/_check_share_sheets.py", "w") as handle:
        handle.write(CHECK)
    sftp.close()
    _, stdout, stderr = client.exec_command(
        "docker cp /tmp/_check_share_sheets.py api-dev:/tmp/_check_share_sheets.py && "
        "docker exec -w /app -e PYTHONPATH=/app/package api-dev python /tmp/_check_share_sheets.py && "
        "curl -sS -m 15 -o /tmp/outline.vue -w 'outline %{http_code} %{time_total}\\n' "
        "http://127.0.0.1:8080/src/views/admin/EncyclopediaOutlineView.vue && "
        "grep -c '选择材料图片' /tmp/outline.vue",
        timeout=40,
    )
    print(stdout.read().decode("utf-8", "replace"))
    err = stderr.read().decode("utf-8", "replace")
    if err.strip():
        print(err[-800:])
    client.close()


if __name__ == "__main__":
    main()
