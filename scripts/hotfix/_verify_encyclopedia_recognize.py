#!/usr/bin/env python3
from __future__ import annotations

import os
import time

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"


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
        logs = run(
            c,
            "docker logs api-dev --since 2m 2>&1 | grep -iE 'Error|Traceback|encyclopedia' | tail -n 40",
        )
        print("LOGS")
        print(logs)
        unit = run(
            c,
            "docker exec -w /app api-dev uv run --no-sync --group test pytest "
            "test/unit/content/test_encyclopedia_recognize.py -q --tb=short",
            timeout=180,
        )
        print(unit)
        return 0 if "passed" in unit else 1
    finally:
        c.close()


if __name__ == "__main__":
    raise SystemExit(main())
