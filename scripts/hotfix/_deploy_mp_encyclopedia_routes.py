#!/usr/bin/env python3
"""Hot-update mini-program encyclopedia routes on the test host."""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
BASE = "http://124.232.148.28:8080"
REPO = Path(__file__).resolve().parents[2]
REL = "backend/server/routers/mp_router.py"


def main() -> int:
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(HOST, username="root", password=PASSWORD, timeout=20)
    sftp = client.open_sftp()
    remote = f"/srv/contentswarm/{REL}"
    sftp.put(str(REPO / REL), remote)
    sftp.close()
    time.sleep(3)
    _, stdout, stderr = client.exec_command(
        "docker logs api-dev --tail 40",
        timeout=30,
    )
    logs = stdout.read().decode("utf-8", "replace") + stderr.read().decode("utf-8", "replace")
    client.close()
    spec = json.loads(urllib.request.urlopen(f"{BASE}/api/openapi.json", timeout=30).read().decode())
    paths = sorted(path for path in spec.get("paths", {}) if "encyclopedia" in path)
    list_code = 0
    try:
        with urllib.request.urlopen(f"{BASE}/api/mp/encyclopedia/files", timeout=20) as response:
            list_code = response.status
    except urllib.error.HTTPError as exc:
        list_code = exc.code
    # urlopen raises on 401; capture that as proof the route exists.
    result = {"paths": paths, "list_code": list_code, "reloaded": "Application startup complete" in logs or "WatchFiles" in logs or "Reloading" in logs}
    print(json.dumps(result, ensure_ascii=True))
    print("---logs---")
    print("\n".join(logs.splitlines()[-15:]))
    return 0 if "/api/mp/encyclopedia/files" in paths and "/api/mp/encyclopedia/shares" in paths else 1


if __name__ == "__main__":
    raise SystemExit(main())
