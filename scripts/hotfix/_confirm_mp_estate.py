#!/usr/bin/env python3
import os
import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
client = paramiko.SSHClient()
client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
client.connect(HOST, username="root", password=PASSWORD, timeout=20)
_, stdout, stderr = client.exec_command(
    "curl -sS -m 8 -o /dev/null -w 'health:%{http_code}\\n' http://127.0.0.1:5050/api/system/health; "
    "curl -sS -m 8 -o /dev/null -w 'mp:%{http_code}\\n' 'http://127.0.0.1:5050/api/mp/estate-buildings?keyword=lingnan'; "
    "curl -sS -m 8 -o /dev/null -w 'pc:%{http_code}\\n' http://127.0.0.1:5050/api/estate-buildings",
    timeout=30,
)
print(stdout.read().decode("utf-8", "replace"))
err = stderr.read().decode("utf-8", "replace")
if err.strip():
    print(err[-300:].encode("ascii", "replace").decode())
client.close()
