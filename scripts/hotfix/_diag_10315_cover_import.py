#!/usr/bin/env python3
import os
import paramiko

PWD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect("172.16.103.15", username="root", password=PWD, timeout=30)
cmd = """
docker exec api-dev grep -n COVER_KIND /app/package/yuxi/services/ai_cover_template_service.py | head -5
docker exec api-dev grep -n COVER_KIND /app/package/yuxi/storage/postgres/models_content.py | head -10 || echo no_cover_in_models
grep -n COVER_KIND /srv/contentswarm/backend/package/yuxi/storage/postgres/models_content.py | head -10 || echo host_no_cover
grep -n COVER_KIND /srv/contentswarm/backend/package/yuxi/services/ai_cover_template_service.py | head -5 || echo host_no_ai_cover
"""
_, o, e = c.exec_command(cmd, timeout=60)
print(o.read().decode())
print(e.read().decode())
c.close()