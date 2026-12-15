#!/usr/bin/env python3
"""Restore 103.15 api-dev: align ai_cover_template_service with models (fix ImportError)."""
from __future__ import annotations

import os
import time
from pathlib import Path

import paramiko

REPO = Path(__file__).resolve().parents[2]
HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
ROOT = "/srv/contentswarm"
OUT = Path(__file__).resolve().with_suffix(".out.txt")

FILES = [
    (
        "backend/package/yuxi/services/ai_cover_template_service.py",
        "/app/package/yuxi/services/ai_cover_template_service.py",
    ),
]


def run(c: paramiko.SSHClient, cmd: str, timeout: int = 180) -> str:
    _, o, e = c.exec_command(cmd, timeout=timeout)
    out = o.read().decode("utf-8", errors="replace")
    err = e.read().decode("utf-8", errors="replace")
    if err.strip():
        out = f"{out}\n[stderr]\n{err}".strip()
    return out


def wait_health(c: paramiko.SSHClient, lines: list[str]) -> bool:
    for i in range(35):
        code = run(
            c,
            "curl -sS -m 6 -o /dev/null -w '%{http_code}' http://127.0.0.1:5050/api/system/health || true",
            timeout=15,
        ).strip()
        lines.append(f"health[{i}]={code}")
        if code == "200":
            return True
        time.sleep(2)
    lines.append(run(c, "docker logs api-dev --tail 20 2>&1", timeout=30))
    return False


def main() -> int:
    lines: list[str] = []
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=PASSWORD, timeout=30)
    try:
        sftp = c.open_sftp()
        for rel, container_path in FILES:
            local = REPO / rel
            remote = f"{ROOT}/{rel.replace(chr(92), '/')}"
            run(c, f"mkdir -p '{Path(remote).parent.as_posix()}'", timeout=20)
            sftp.put(str(local), remote)
            run(c, f"docker cp '{remote}' api-dev:{container_path}", timeout=45)
            lines.append(f"PUT {rel}")
        sftp.close()

        lines.append(
            run(c, f"cd {ROOT} && docker compose --env-file .env restart api worker", timeout=120)
        )
        ok = wait_health(c, lines)
        via8080 = run(
            c,
            "curl -sS -m 8 -o /dev/null -w '%{http_code}' http://127.0.0.1:8080/api/system/health || true",
            timeout=15,
        ).strip()
        lines.append(f"health_8080={via8080}")
        worker = run(c, "docker ps --filter name=worker-dev --format '{{.Status}}'", timeout=20).strip()
        lines.append(f"worker={worker}")
        ok = ok and via8080 == "200" and worker.startswith("Up") and "Restarting" not in worker
    finally:
        c.close()

    text = "\n".join(lines)
    OUT.write_text(text, encoding="utf-8")
    print(text)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())