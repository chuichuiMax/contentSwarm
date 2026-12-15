#!/usr/bin/env python3
import os
import paramiko

PWD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
for host, root in (
    ("172.16.103.15", "/srv/contentswarm"),
    ("172.16.103.17", "/opt/contentSwarm"),
):
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(host, username="root", password=PWD, timeout=30)
    _, o, _ = c.exec_command(
        f"grep -n 'COVER_KIND_IMAGE_TEXT' {root}/backend/package/yuxi/storage/postgres/models_content.py 2>/dev/null | head; "
        f"docker exec api-dev grep -n 'COVER_KIND_IMAGE_TEXT' /app/package/yuxi/storage/postgres/models_content.py 2>/dev/null | head",
        timeout=60,
    )
    print(f"=== {host} ===")
    print(o.read().decode() or "(missing)")
    c.close()