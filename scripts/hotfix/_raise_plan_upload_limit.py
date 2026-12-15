#!/usr/bin/env python3
"""Raise the product-plan upload limit on the test host."""
from __future__ import annotations

import os
import time
from pathlib import Path

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
ROOT = Path(r"c:\hirunAI\cowxiao\contentSwarm")
LIVE = "/etc/nginx/conf.d/contentswarm-dev-proxy.conf"
BLOCK = r"""
    location ^~ /api/estate-buildings/admin-platform/plan-files {
        client_max_body_size 300M;
        client_body_timeout 300s;
        proxy_pass http://127.0.0.1:5050;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header Connection "";
        proxy_buffering off;
        proxy_cache off;
        proxy_read_timeout 1800s;
        proxy_send_timeout 1800s;
    }

"""
PATCH = r"""
from pathlib import Path
path = Path("/etc/nginx/conf.d/contentswarm-dev-proxy.conf")
text = path.read_text(encoding="utf-8")
needle = "    location ^~ /api/ {\n"
block = open("/tmp/plan-files.nginx", encoding="utf-8").read()
if "admin-platform/plan-files" not in text:
    if needle not in text:
        raise SystemExit("api location missing")
    text = text.replace(needle, block + needle, 1)
    path.write_text(text, encoding="utf-8")
    print("inserted")
else:
    print("already")
"""


def main() -> None:
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(HOST, username="root", password=PASSWORD, timeout=20)
    sftp = client.open_sftp()
    sftp.put(
        str(ROOT / "backend/server/routers/estate_building_router.py"),
        "/srv/contentswarm/backend/server/routers/estate_building_router.py",
    )
    with sftp.file("/tmp/plan-files.nginx", "w") as handle:
        handle.write(BLOCK)
    with sftp.file("/tmp/_patch_plan_nginx.py", "w") as handle:
        handle.write(PATCH)
    sftp.close()
    time.sleep(1)
    _, stdout, stderr = client.exec_command(
        "python3 /tmp/_patch_plan_nginx.py && nginx -t && nginx -s reload && "
        "nginx -T 2>/dev/null | grep -n 'plan-files\\|client_max_body_size' | head -20",
        timeout=30,
    )
    print(stdout.read().decode("utf-8", "replace").encode("ascii", "replace").decode())
    err = stderr.read().decode("utf-8", "replace")
    if err.strip():
        print(err[-600:].encode("ascii", "replace").decode())
    client.close()


if __name__ == "__main__":
    main()
