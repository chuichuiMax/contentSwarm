#!/usr/bin/env python3
from __future__ import annotations

import os
import time
from pathlib import Path

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
REPO = Path(__file__).resolve().parents[2]


def run(c, cmd, timeout=90):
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
        local = REPO / "backend/test/unit/content/test_encyclopedia_recognize.py"
        remote = "/srv/contentswarm/backend/test/unit/content/test_encyclopedia_recognize.py"
        sftp = c.open_sftp()
        sftp.put(str(local), remote)
        sftp.close()
        print(run(c, f"docker cp '{remote}' api-dev:/app/test/unit/content/test_encyclopedia_recognize.py").strip())
        logs = run(c, "docker logs api-dev --tail 40 2>&1")
        print(logs[-1500:].encode("ascii", "replace").decode())
        unit = run(
            c,
            "docker exec -w /app api-dev python -c \""
            "import test.unit.content.test_encyclopedia_recognize as t; "
            "t.test_extract_docx_paragraphs(); "
            "t.test_normalize_outline_keeps_parts_and_drops_empty_items(); "
            "t.test_parse_outline_json_reads_fenced_payload(); "
            "t.test_extract_rejects_image(); "
            "print('UNIT_OK')\"",
            timeout=90,
        )
        print(unit.encode("ascii", "replace").decode())
        health = run(
            c,
            "curl -sS -m 8 -o /dev/null -w '%{http_code}' http://127.0.0.1:5050/api/system/health || true",
        ).strip()
        print("health", health)
        return 0 if "UNIT_OK" in unit and health == "200" else 1
    finally:
        c.close()


if __name__ == "__main__":
    raise SystemExit(main())
