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
    "web/src/views/EncyclopediaShareView.vue",
    "web/src/views/admin/HongyangEncyclopediaView.vue",
    "web/src/views/admin/BuildingUnitFolderView.vue",
    "web/src/components/shared/ImageTapPreview.vue",
    "web/src/components/shared/ClassicFolderIcon.vue",
    "web/src/composables/useImageTapPreview.js",
    "web/vite.config.js",
    "docker/nginx/contentswarm-host-dev-proxy.conf",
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
            print("PUT", rel)
        sftp.close()
        local_nginx = REPO / "docker/nginx/contentswarm-host-dev-proxy.conf"
        remote_nginx = "/srv/contentswarm/docker/nginx/contentswarm-host-dev-proxy.conf"
        host_nginx = "/etc/nginx/conf.d/contentswarm-dev-proxy.conf"
        with c.open_sftp().file(host_nginx, "w") as nh:
            nh.write(local_nginx.read_bytes())
        print(
            run(
                c,
                f"grep -q 'share/encyclopedia' {remote_nginx} && nginx -t && systemctl reload nginx",
                timeout=60,
            )
        )
        verify = run(
            c,
            "grep -c 百科首页 /srv/contentswarm/web/src/views/admin/HongyangEncyclopediaView.vue || true; "
            "grep -c unit-hero /srv/contentswarm/web/src/views/EncyclopediaShareView.vue || true",
            timeout=30,
        ).strip()
        print("verify", verify)
        print(run(c, "cd /srv/contentswarm && docker compose --env-file .env restart api", timeout=120))
        unit = run(
            c,
            "docker exec -w /app api-dev python -c \""
            "from yuxi.services.encyclopedia_recognize_service import prepare_share_outline; "
            "o=prepare_share_outline('t',[],sheet_groups=[{'label':'效果图','sheets':[{'title':'客厅','url':'/public/images/u/x.jpg'}]}]); "
            "assert o['sheet_groups'][0]['sheets'][0]['material_type']=='效果图'; print('OK')\"",
            timeout=60,
        )
        print(unit)
        return 0 if "OK" in unit else 1
    finally:
        c.close()


if __name__ == "__main__":
    raise SystemExit(main())