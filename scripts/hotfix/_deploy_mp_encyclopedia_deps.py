#!/usr/bin/env python3
"""Upload the requirement-list code the mini-program router now imports, then check encyclopedia routes."""
from __future__ import annotations

import os
import time
from pathlib import Path

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
REPO = Path(__file__).resolve().parents[2]
FILES = (
    "backend/package/yuxi/services/requirement_list_service.py",
    "backend/package/yuxi/storage/postgres/models_content.py",
)


def main() -> int:
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(HOST, username="root", password=PASSWORD, timeout=20)
    sftp = client.open_sftp()
    for rel in FILES:
        remote = f"/srv/contentswarm/{rel}"
        print("put", rel, flush=True)
        sftp.put(str(REPO / rel), remote)
        print("done", rel, flush=True)
    sftp.close()
    code = ""
    logs = ""
    for _ in range(20):
        time.sleep(3)
        _, stdout, stderr = client.exec_command(
            "curl -sS -m 5 -o /dev/null -w '%{http_code}' http://127.0.0.1:5050/api/system/health || true; echo; "
            "curl -sS -m 5 -o /dev/null -w 'files:%{http_code}\\n' http://127.0.0.1:5050/api/mp/encyclopedia/files || true; "
            "curl -sS -m 5 -o /dev/null -w 'shares:%{http_code}\\n' -X POST http://127.0.0.1:5050/api/mp/encyclopedia/shares "
            "-H 'Content-Type: application/json' -d '{\"title\":\"\",\"parts\":[]}' || true",
            timeout=20,
        )
        text = stdout.read().decode("utf-8", "replace")
        print(text.strip())
        if "files:401" in text or "files:200" in text:
            code = text
            break
        _, stdout, stderr = client.exec_command("docker logs api-dev --tail 25", timeout=20)
        logs = stdout.read().decode("utf-8", "replace") + stderr.read().decode("utf-8", "replace")
    client.close()
    if logs and "files:401" not in code and "files:200" not in code:
        print("---logs---")
        print("\n".join(logs.splitlines()[-25:]))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
