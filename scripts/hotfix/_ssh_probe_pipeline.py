#!/usr/bin/env python3
import os
import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"


def run(c, cmd, t=60):
    _, o, e = c.exec_command(cmd, timeout=t)
    return (o.read() + e.read()).decode("utf-8", "replace")


c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(HOST, username="root", password=PASSWORD, timeout=20)
cmds = [
    "docker exec api-dev test -f /app/scripts/hunan_fang_loupan_pipeline.py && echo script_ok",
    "docker exec api-dev sh -c 'which python; python --version'",
    "docker exec api-dev sh -c 'echo FANG_CDP_URL=$FANG_CDP_URL'",
    "docker exec api-dev timeout 12 python -u /app/scripts/hunan_fang_loupan_pipeline.py --steps housedetail --data-root /tmp/hunan-loupan-data --limit 1 2>&1 | tail -20",
]
for cmd in cmds:
    print("===", cmd[:90])
    print(run(c, cmd, 90))
c.close()