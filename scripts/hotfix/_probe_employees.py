#!/usr/bin/env python3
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
        return "TIMEOUT " + cmd[:80]
    return b"".join(chunks).decode("utf-8", "replace")


c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(HOST, username="root", password=PASSWORD, timeout=20)
cmds = [
    "command -v google-chrome chromium chromium-browser google-chrome-stable node npm npx || true; ls /opt/google/chrome/chrome /usr/bin/chromium* 2>/dev/null || true",
    "docker ps --format '{{.Names}}' | head -30",
    "curl -s -o /dev/null -w 'vite_employees %{http_code}\\n' http://127.0.0.1:5173/src/views/EmployeeManageView.vue",
    "docker logs api-dev --since 6h 2>&1 | grep -E 'employees|Employee' | tail -40",
    "docker logs web-dev --since 6h 2>&1 | grep -E 'EmployeeManage|error|Internal' | tail -30",
]
for cmd in cmds:
    print("===", cmd[:90])
    print(run(c, cmd)[:4000])
c.close()
