#!/usr/bin/env python3
"""测试机：部署 mp_router + estate/hi_run designer 服务并重启 api；生产：仅写入 HI_RUN_DESIGNER_API_KEY。"""
from __future__ import annotations

import os
import time
from pathlib import Path

import paramiko

REPO = Path(__file__).resolve().parents[2]
TEST_HOST = "172.16.103.15"
PROD_HOST = "172.16.103.17"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
API_KEY = (os.environ.get("HI_RUN_DESIGNER_API_KEY") or "eaa1f02e42aa7ab93694aab13628d931").strip()

TEST_ROOT = "/srv/contentswarm"
PROD_ROOT = "/opt/contentSwarm"
OUT = Path(__file__).resolve().with_suffix(".out.txt")

TEST_FILES = [
    ("backend/server/routers/mp_router.py", "/app/server/routers/mp_router.py"),
    ("backend/package/yuxi/services/estate_project_service.py", "/app/package/yuxi/services/estate_project_service.py"),
    ("backend/package/yuxi/services/hi_run_designer_service.py", "/app/package/yuxi/services/hi_run_designer_service.py"),
]


def run(c: paramiko.SSHClient, cmd: str, timeout: int = 180) -> str:
    _, stdout, stderr = c.exec_command(cmd, timeout=timeout)
    return (stdout.read() + stderr.read()).decode("utf-8", "replace")


def patch_env(root: str, c: paramiko.SSHClient, lines: list[str]) -> None:
    cmd = (
        f"grep -q '^HI_RUN_DESIGNER_API_KEY=' {root}/.env && "
        f"sed -i 's/^HI_RUN_DESIGNER_API_KEY=.*/HI_RUN_DESIGNER_API_KEY={API_KEY}/' {root}/.env || "
        f"echo 'HI_RUN_DESIGNER_API_KEY={API_KEY}' >> {root}/.env"
    )
    lines.append(f"env_patch@{root}: " + run(c, cmd, timeout=60).strip())


def wait_health(c: paramiko.SSHClient, container: str, lines: list[str]) -> bool:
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
    lines.append(run(c, f"docker logs {container} --tail 25 2>&1", timeout=30))
    return False


def main() -> int:
    lines: list[str] = []

    # --- test ---
    tc = paramiko.SSHClient()
    tc.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    tc.connect(TEST_HOST, username="root", password=PASSWORD, timeout=20)
    try:
        sftp = tc.open_sftp()
        for rel, container_path in TEST_FILES:
            local = REPO / rel
            remote = f"{TEST_ROOT}/{rel.replace(chr(92), '/')}"
            run(tc, f"mkdir -p '{Path(remote).parent.as_posix()}'", timeout=20)
            sftp.put(str(local), remote)
            run(tc, f"docker cp '{remote}' api-dev:{container_path}", timeout=45)
            lines.append(f"TEST PUT {rel}")
        sftp.close()

        lines.append(run(tc, f"cd {TEST_ROOT} && docker compose --env-file .env restart api", timeout=120))
        if not wait_health(tc, "api-dev", lines):
            lines.append("TEST health FAILED")
            OUT.write_text("\n".join(lines), encoding="utf-8")
            print("\n".join(lines))
            return 1

        verify = run(
            tc,
            "docker exec api-dev python -c \""
            "import inspect; "
            "from server.routers import mp_router; "
            "from yuxi.services import hi_run_designer_service, estate_project_service; "
            "assert hasattr(mp_router, 'mp'); "
            "print('TEST_IMPORT_OK')\"",
            timeout=60,
        )
        lines.append(verify.strip())
    finally:
        tc.close()

    # --- prod env only ---
    pc = paramiko.SSHClient()
    pc.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    pc.connect(PROD_HOST, username="root", password=PASSWORD, timeout=20)
    try:
        patch_env(PROD_ROOT, pc, lines)
        lines.append(run(pc, "docker restart api-dev", timeout=120))
        time.sleep(12)
        if not wait_health(pc, "api-dev", lines):
            lines.append("PROD health FAILED after env")
        else:
            key_set = run(
                pc,
                f"grep '^HI_RUN_DESIGNER_API_KEY=' {PROD_ROOT}/.env | cut -d= -f1",
                timeout=20,
            ).strip()
            lines.append(f"PROD env key present: {key_set == 'HI_RUN_DESIGNER_API_KEY'}")
    finally:
        pc.close()

    text = "\n".join(lines)
    OUT.write_text(text, encoding="utf-8")
    # 避免把完整 key 打进控制台
    safe = text.replace(API_KEY, "(set)")
    print(safe)
    ok = "TEST_IMPORT_OK" in text and "health[0]=200" in text or any("health[" in ln and "=200" in ln for ln in lines)
    return 0 if ok and "TEST health FAILED" not in text else 1


if __name__ == "__main__":
    raise SystemExit(main())