#!/usr/bin/env python3
"""Deploy estate project list + designer info proxy to test server."""

from __future__ import annotations

import os
import time
from pathlib import Path

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
REPO = Path(__file__).resolve().parents[2]
API_KEY = os.environ.get("HI_RUN_DESIGNER_API_KEY", "").strip()
REMOTE_ROOT = "/srv/contentswarm"
OUT = Path(__file__).resolve().with_suffix(".out.txt")

FILES = [
    "backend/package/yuxi/services/estate_project_service.py",
    "backend/package/yuxi/services/hi_run_designer_service.py",
    "backend/server/routers/estate_building_router.py",
    "web/src/apis/estate_building_api.js",
    "web/src/views/admin/BuildingManageView.vue",
    "web/src/components/admin/DesignerProfileModal.vue",
    "docker-compose.yml",
]


def run(c, cmd: str, timeout: int = 180) -> str:
    chan = c.get_transport().open_session()
    chan.settimeout(timeout)
    chan.exec_command(cmd)
    chunks: list[bytes] = []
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
    return b"".join(chunks).decode("utf-8", "replace")


def main() -> int:
    if not API_KEY:
        raise SystemExit("set HI_RUN_DESIGNER_API_KEY before deploy")

    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(HOST, username="root", password=PASSWORD, timeout=20)
    lines: list[str] = []
    try:
        sftp = client.open_sftp()
        for rel in FILES:
            local = REPO / rel
            remote = f"{REMOTE_ROOT}/{rel.replace(chr(92), '/')}"
            run(client, f"mkdir -p '{Path(remote).parent.as_posix()}'", timeout=20)
            sftp.put(str(local), remote)
            lines.append(f"PUT {rel}")
        sftp.close()

        env_patch = (
            f"grep -q '^HI_RUN_DESIGNER_API_KEY=' {REMOTE_ROOT}/.env && "
            f"sed -i 's/^HI_RUN_DESIGNER_API_KEY=.*/HI_RUN_DESIGNER_API_KEY={API_KEY}/' {REMOTE_ROOT}/.env || "
            f"echo 'HI_RUN_DESIGNER_API_KEY={API_KEY}' >> {REMOTE_ROOT}/.env"
        )
        lines.append(run(client, env_patch, timeout=60))

        lines.append(
            run(client, f"cd {REMOTE_ROOT} && docker compose --env-file .env up -d api web", timeout=180)
        )

        for i in range(30):
            code = run(
                client,
                "curl -sS -m 5 -o /dev/null -w '%{http_code}' http://127.0.0.1:5050/api/system/health || true",
                timeout=20,
            ).strip()
            lines.append(f"health[{i}]={code}")
            if code == "200":
                break
            time.sleep(2)

        lines.append(
            run(
                client,
                "docker exec -w /app api-dev python -c \""
                "import os; "
                "from yuxi.services.hi_run_designer_service import fetch_designer_info_sync; "
                "assert os.environ.get('HI_RUN_DESIGNER_API_KEY'); "
                "d=fetch_designer_info_sync(name='李申彪', store='长沙芙蓉店'); "
                "assert d.get('title'); print('DESIGNER_OK', d.get('title'))\"",
                timeout=90,
            )
        )

        text = "\n".join(lines)
        OUT.write_text(text, encoding="utf-8")
        print(text.encode("ascii", "replace").decode("ascii")[-4000:])
        return 0 if "DESIGNER_OK" in text else 1
    finally:
        client.close()


if __name__ == "__main__":
    raise SystemExit(main())