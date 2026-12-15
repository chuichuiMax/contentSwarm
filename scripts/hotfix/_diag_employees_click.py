#!/usr/bin/env python3
from __future__ import annotations

import os
import time

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"


def run(c, cmd, timeout=40):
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
            "docker logs api-dev --since 2h 2>&1 | grep -iE 'employees|Employee|Traceback|ERROR' | tail -n 40",
        )
        print("API")
        print(logs.encode("ascii", "replace").decode())
        web = run(
            c,
            "docker logs web-dev --since 2h 2>&1 | grep -iE 'EmployeeManage|error|Internal' | tail -n 30",
        )
        print("WEB")
        print(web.encode("ascii", "replace").decode())
        code = run(
            c,
            "curl -s -o /tmp/emp.js -w '%{http_code}' 'http://127.0.0.1:5173/src/views/EmployeeManageView.vue'",
        ).strip()
        print("vite", code)
        err = run(c, "grep -n 'Internal\\|Error' /tmp/emp.js | head -n 10 || true")
        print(err.encode("ascii", "replace").decode()[:800])
        return 0
    finally:
        c.close()


if __name__ == "__main__":
    raise SystemExit(main())
