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
        raise TimeoutError(cmd[:120])
    return b"".join(chunks).decode("utf-8", "replace")


def main() -> int:
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=PASSWORD, timeout=20)
    try:
        codes = []
        for name in ("BuildingUnitGalleryView.vue", "BuildingUnitFolderView.vue"):
            code = run(
                c,
                "curl -s -o /tmp/unit-gallery.vue.js -w '%{http_code}' "
                f"'http://127.0.0.1:5173/src/views/admin/{name}'",
            ).strip()
            print(name, code)
            codes.append(code)
            if code != "200":
                print(run(c, "head -c 500 /tmp/unit-gallery.vue.js; echo"))
        logs = run(c, "docker logs web-dev --since 30s 2>&1 | grep -iE 'error|fail' | tail -n 20 || true")
        print(logs)
        return 0 if codes == ["200", "200"] else 1
    finally:
        c.close()


if __name__ == "__main__":
    raise SystemExit(main())
