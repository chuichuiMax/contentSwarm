#!/usr/bin/env python3
from __future__ import annotations

import os
import time
from pathlib import Path

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
REPO = Path(__file__).resolve().parents[2]
REL = "backend/package/yuxi/services/mp_service.py"


def main() -> int:
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(HOST, username="root", password=PASSWORD, timeout=20)
    remote = f"/srv/contentswarm/{REL}"
    sftp = client.open_sftp()
    print("put", flush=True)
    sftp.put(str(REPO / REL), remote)
    sftp.close()
    print("done", flush=True)
    time.sleep(8)
    _, stdout, stderr = client.exec_command(
        "curl -sS -m 5 -o /dev/null -w 'health:%{http_code} ' http://127.0.0.1:5050/api/system/health || true; "
        "curl -sS -m 5 -o /dev/null -w 'files:%{http_code}\\n' http://127.0.0.1:5050/api/mp/encyclopedia/files || true; "
        "docker logs api-dev --tail 18",
        timeout=30,
    )
    print(stdout.read().decode("utf-8", "replace"))
    err = stderr.read().decode("utf-8", "replace")
    if err.strip():
        print(err[-1200:])
    client.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
