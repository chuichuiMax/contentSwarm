#!/usr/bin/env python3
from __future__ import annotations

import os
import sys

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
FOLLOW = "--follow" in sys.argv
LINES = 50
for arg in sys.argv[1:]:
    if arg.isdigit():
        LINES = int(arg)


def main() -> int:
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=PASSWORD, timeout=20)
    try:
        if FOLLOW:
            cmd = "docker exec api-dev tail -f /tmp/hunan-loupan-data/pipeline.log"
            chan = c.get_transport().open_session()
            chan.exec_command(cmd)
            import time

            deadline = time.time() + 25
            while time.time() < deadline:
                if chan.recv_ready():
                    sys.stdout.buffer.write(chan.recv(65535))
                    sys.stdout.flush()
                if chan.recv_stderr_ready():
                    sys.stderr.buffer.write(chan.recv_stderr(65535))
                    sys.stderr.flush()
                if chan.exit_status_ready():
                    break
                time.sleep(0.2)
            chan.close()
            return 0

        cmd = (
            "docker exec api-dev sh -c "
            f"'wc -l /tmp/hunan-loupan-data/pipeline.log 2>/dev/null; "
            f"tail -n {LINES} /tmp/hunan-loupan-data/pipeline.log'"
        )
        _, stdout, stderr = c.exec_command(cmd, timeout=30)
        out = stdout.read().decode("utf-8", "replace")
        err = stderr.read().decode("utf-8", "replace")
        if out:
            print(out)
        if err:
            print(err, file=sys.stderr)
        _, stdout2, _ = c.exec_command(
            "docker exec api-dev sh -c 'pgrep -af hunan_fang; echo exit=$?'", timeout=15
        )
        print("--- process ---")
        print(stdout2.read().decode("utf-8", "replace"))
        return 0
    finally:
        c.close()


if __name__ == "__main__":
    raise SystemExit(main())