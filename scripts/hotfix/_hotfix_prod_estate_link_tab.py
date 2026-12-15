#!/usr/bin/env python3
"""Upload missing estate_building_link_tab.py and restart production API."""
from __future__ import annotations

import time
from pathlib import Path, PurePosixPath

import paramiko

HOST = "172.16.103.17"
PASSWORD = "Hirun2026@"
REPO = Path(__file__).resolve().parents[2]
REL = "backend/package/yuxi/services/estate_building_link_tab.py"


def run(c, cmd, t=120):
    _, o, e = c.exec_command(cmd, timeout=t)
    return (o.read() + e.read()).decode("utf-8", "replace")


def main():
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=PASSWORD, timeout=30)
    try:
        remote = f"/opt/contentSwarm/{PurePosixPath(REL)}"
        sftp = c.open_sftp()
        sftp.put(str(REPO / REL), remote)
        sftp.close()
        print("PUT", REL)
        print(run(c, "docker restart api-dev"))
        for i in range(40):
            time.sleep(3)
            code = run(
                c,
                "curl -sS -m 6 -o /dev/null -w '%{http_code}' http://127.0.0.1:5050/api/system/health || echo x",
            ).strip()
            print(f"health[{i}]={code}")
            if code == "200":
                print(run(c, "docker logs api-dev --tail 8 2>&1"))
                return 0
        print(run(c, "docker logs api-dev --tail 40 2>&1"))
        return 1
    finally:
        c.close()


if __name__ == "__main__":
    raise SystemExit(main())