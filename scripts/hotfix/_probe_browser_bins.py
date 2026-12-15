#!/usr/bin/env python3
import os, time, paramiko
HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"

def run(c, cmd, timeout=30):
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
        return "TIMEOUT"
    return b"".join(chunks).decode("utf-8", "replace")

c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(HOST, username="root", password=PASSWORD, timeout=20)
print(run(c, "docker exec contentswarm-hycanvas-app-1 sh -c 'command -v node; ls /root/.npm/_npx 2>/dev/null | head; find /root /app /usr -name chrome -o -name chromium -o -name playwright 2>/dev/null | head -20'"))
print("---web---")
print(run(c, "docker exec web-dev sh -c 'command -v node; node -v'"))
c.close()
