#!/usr/bin/env python3
import os
import paramiko

PWD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect("172.16.103.15", username="root", password=PWD, timeout=30)
_, o, _ = c.exec_command(
    "grep -n 'cover_kind\\|normalize_cover_kind\\|COVER_KIND' "
    "/srv/contentswarm/backend/package/yuxi/services/ai_cover_template_service.py",
    timeout=60,
)
print(o.read().decode())
c.close()