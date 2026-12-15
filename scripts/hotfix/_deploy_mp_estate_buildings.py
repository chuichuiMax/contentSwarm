#!/usr/bin/env python3
"""Deploy the mini-program building list route and confirm it is live."""
from __future__ import annotations

import os
import time
from pathlib import Path

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
LOCAL = Path(r"c:\hirunAI\cowxiao\contentSwarm\backend\server\routers\mp_router.py")
REMOTE = "/srv/contentswarm/backend/server/routers/mp_router.py"

client = paramiko.SSHClient()
client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
client.connect(HOST, username="root", password=PASSWORD, timeout=20)
sftp = client.open_sftp()
sftp.put(str(LOCAL), REMOTE)
sftp.close()

code = ""
logs = ""
for _ in range(15):
    time.sleep(2)
    _, stdout, _ = client.exec_command(
        "curl -sS -m 8 -o /dev/null -w 'health:%{http_code}\\n' http://127.0.0.1:5050/api/system/health || true; "
        "curl -sS -m 8 -o /dev/null -w 'mp:%{http_code}\\n' http://127.0.0.1:5050/api/mp/estate-buildings || true",
        timeout=20,
    )
    text = stdout.read().decode("utf-8", "replace")
    print(text.strip())
    if "mp:401" in text or "mp:200" in text:
        code = text
        break
    _, stdout, stderr = client.exec_command("docker logs api-dev --tail 30", timeout=20)
    logs = stdout.read().decode("utf-8", "replace") + stderr.read().decode("utf-8", "replace")

if "mp:401" not in code and "mp:200" not in code:
    print("---logs---")
    print("\n".join(logs.splitlines()[-30:]).encode("ascii", "replace").decode())
    client.close()
    raise SystemExit(1)

_, stdout, _ = client.exec_command(
    "curl -sS -m 8 http://127.0.0.1:5050/openapi.json | python3 -c \"import json,sys; paths=json.load(sys.stdin).get('paths',{}); print('/api/mp/estate-buildings' in paths)\"",
    timeout=20,
)
print("openapi", stdout.read().decode("utf-8", "replace").strip())
client.close()
