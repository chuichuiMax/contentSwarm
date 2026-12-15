#!/usr/bin/env python3
from __future__ import annotations

import os
import time
from pathlib import Path

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
REPO = Path(__file__).resolve().parents[2]
FILES = [
    "backend/package/yuxi/storage/postgres/models_content.py",
    "backend/package/yuxi/repositories/encyclopedia_file_repository.py",
    "backend/package/yuxi/services/encyclopedia_recognize_service.py",
    "backend/server/routers/encyclopedia_router.py",
    "backend/server/routers/__init__.py",
    "backend/test/unit/content/test_encyclopedia_recognize.py",
    "web/src/apis/encyclopedia_api.js",
    "web/src/views/admin/EncyclopediaOutlineView.vue",
    "web/src/views/admin/HongyangEncyclopediaView.vue",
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
        raise TimeoutError(cmd[:160])
    return b"".join(chunks).decode("utf-8", "replace")


def main() -> int:
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=PASSWORD, timeout=20)
    try:
        sftp = c.open_sftp()
        for rel in FILES:
            remote = f"/srv/contentswarm/{rel}"
            sftp.put(str(REPO / rel), remote)
            print("put", rel)
            if rel.startswith("backend/"):
                container_path = "/app/" + rel[len("backend/") :]
                print(run(c, f"docker cp '{remote}' api-dev:{container_path}", timeout=30).strip())
        sftp.close()
        print(run(c, "cd /srv/contentswarm && docker compose --env-file .env restart api", timeout=120)[-400:].encode("ascii", "replace").decode())
        health = ""
        for _ in range(20):
            health = run(
                c,
                "curl -sS -m 5 -o /dev/null -w '%{http_code}' http://127.0.0.1:5050/api/system/health || true",
                timeout=20,
            ).strip()
            if health == "200":
                break
            time.sleep(2)
        print("health", health)
        table = run(
            c,
            "docker exec -w /app api-dev python -c \""
            "import asyncio; from sqlalchemy import text; "
            "from yuxi.storage.postgres.manager import pg_manager\n"
            "async def main():\n"
            "  async with pg_manager.get_async_session_context() as db:\n"
            "    print('TABLE', await db.scalar(text(\\\"select to_regclass('public.encyclopedia_files')\\\")))\n"
            "asyncio.run(main())\"",
            timeout=90,
        )
        print(table.encode("ascii", "replace").decode())
        unit = run(
            c,
            "docker exec -w /app api-dev python -c \""
            "import test.unit.content.test_encyclopedia_recognize as t; "
            "t.test_extract_docx_paragraphs(); "
            "t.test_normalize_outline_keeps_parts_and_drops_empty_items(); "
            "t.test_parse_outline_json_reads_fenced_payload(); "
            "t.test_saved_file_dict_keeps_outline(); "
            "t.test_extract_rejects_image(); "
            "print('UNIT_OK')\"",
            timeout=90,
        )
        print(unit.encode("ascii", "replace").decode())
        code = run(
            c,
            "curl -s -o /dev/null -w '%{http_code}' "
            "'http://127.0.0.1:5173/src/views/admin/HongyangEncyclopediaView.vue'",
        ).strip()
        print("vite", code)
        return 0 if "UNIT_OK" in unit and "encyclopedia_files" in table and code == "200" else 1
    finally:
        c.close()


if __name__ == "__main__":
    raise SystemExit(main())
