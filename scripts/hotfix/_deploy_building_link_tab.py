#!/usr/bin/env python3
from __future__ import annotations

import os
import time
from pathlib import Path

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
REPO = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().with_suffix(".out.txt")

FILES = [
    "backend/package/yuxi/services/estate_building_link_tab.py",
    "backend/package/yuxi/repositories/estate_building_repository.py",
    "backend/package/yuxi/services/estate_building_service.py",
    "backend/server/routers/estate_building_router.py",
    "backend/test/unit/content/test_estate_building_link_tab.py",
    "web/src/views/admin/BuildingManageView.vue",
    "docs/develop-guides/changelog.md",
]


def run(c, cmd, timeout=180):
    chan = c.get_transport().open_session()
    chan.settimeout(timeout)
    chan.exec_command(cmd)
    chunks = []
    deadline = time.time() + timeout
    while time.time() < deadline:
        if chan.recv_ready():
            chunks.append(chan.recv(65535))
        if chan.recv_stderr_ready():
            chunks.append(chan.recv_stderr(65535))
        if chan.exit_status_ready():
            while chan.recv_ready():
                chunks.append(chan.recv(65535))
            while chan.recv_stderr_ready():
                chunks.append(chan.recv_stderr(65535))
            break
        time.sleep(0.05)
    else:
        chan.close()
        raise TimeoutError(cmd[:120])
    return b"".join(chunks).decode("utf-8", "replace")


def main() -> int:
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=PASSWORD, timeout=20)
    lines = []
    try:
        sftp = c.open_sftp()
        for rel in FILES:
            local = REPO / rel
            remote = f"/srv/contentswarm/{rel.replace(chr(92), '/')}"
            remote_dir = str(Path(remote).parent).replace("\\", "/")
            run(c, f"mkdir -p '{remote_dir}'", timeout=20)
            sftp.put(str(local), remote)
            if rel.startswith("backend/package/") or rel.startswith("backend/server/") or rel.startswith("backend/test/"):
                container_path = "/app/" + rel[len("backend/") :].replace("\\", "/")
                for container in ("api-dev", "worker-dev"):
                    run(c, f"docker cp '{remote}' {container}:{container_path}", timeout=30)
            lines.append(f"PUT {rel}")
        sftp.close()

        lines.append(run(c, "cd /srv/contentswarm && docker compose --env-file .env restart api", timeout=120))
        ok = False
        for i in range(30):
            code = run(
                c,
                "curl -sS -m 5 -o /dev/null -w '%{http_code}' http://127.0.0.1:5050/api/system/health || true",
                timeout=20,
            ).strip()
            lines.append(f"health[{i}]={code}")
            if code == "200":
                ok = True
                break
            time.sleep(2)

        unit = run(
            c,
            "timeout 90 docker exec -w /app api-dev python -c \""
            "from yuxi.services.estate_building_link_tab import linkage_label; "
            "assert linkage_label(code='F1', source='房天下', detail_profile={})=='房天下未匹配'; "
            "print('UNIT_OK')\"",
            timeout=120,
        )
        lines.append(unit)

        text = "\n".join(lines)
        OUT.write_text(text, encoding="utf-8")
        print(text.encode("ascii", "replace").decode("ascii")[-4000:])
        return 0 if ok and "UNIT_OK" in unit else 1
    finally:
        c.close()


if __name__ == "__main__":
    raise SystemExit(main())