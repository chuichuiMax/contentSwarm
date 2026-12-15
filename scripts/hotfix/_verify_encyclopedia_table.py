#!/usr/bin/env python3
from __future__ import annotations

import os
import time

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"


def run(c, cmd, timeout=60):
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
        table = run(
            c,
            "docker exec postgres psql -U postgres -d yuxi -tAc \"select to_regclass('public.encyclopedia_files');\"",
        )
        print("TABLE", table.encode("ascii", "replace").decode().strip())
        unit = run(
            c,
            "docker exec -w /app api-dev python -c \""
            "import test.unit.content.test_encyclopedia_recognize as t; "
            "t.test_saved_file_dict_keeps_outline(); "
            "t.test_extract_docx_paragraphs(); "
            "print('UNIT_OK')\"",
            timeout=60,
        )
        print(unit.encode("ascii", "replace").decode())
        code = run(
            c,
            "curl -s -o /dev/null -w '%{http_code}' "
            "'http://127.0.0.1:5173/src/views/admin/HongyangEncyclopediaView.vue'",
        ).strip()
        print("vite", code)
        logs = run(c, "docker logs api-dev --tail 30 2>&1 | grep -iE 'error|encyclopedia|Traceback' | tail -n 20 || true")
        print(logs.encode("ascii", "replace").decode())
        return 0 if "encyclopedia_files" in table and "UNIT_OK" in unit and code == "200" else 1
    finally:
        c.close()


if __name__ == "__main__":
    raise SystemExit(main())
