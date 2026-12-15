#!/usr/bin/env python3
"""Restart the compromised Vite dev server and confirm the homepage module loads."""
from __future__ import annotations

import os
import time

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"

client = paramiko.SSHClient()
client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
client.connect(HOST, username="root", password=PASSWORD, timeout=20)
_, stdout, stderr = client.exec_command(
    "grep -R -l -E 'GHOST_OK|_lilith|FORCE_S0_OK' /srv/contentswarm/web/src /srv/contentswarm/web/index.html /srv/contentswarm/web/vite.config.js 2>/dev/null || echo files_clean; "
    "docker restart web-dev",
    timeout=60,
)
print(stdout.read().decode("utf-8", "replace").encode("ascii", "replace").decode())
err = stderr.read().decode("utf-8", "replace")
if err.strip():
    print(err[-300:].encode("ascii", "replace").decode())

ready = ""
for i in range(20):
    time.sleep(2)
    _, stdout, _ = client.exec_command(
        "curl -sS -m 8 -o /dev/null -w 'home:%{http_code} ' http://127.0.0.1:8080/; "
        "curl -sS -m 8 -o /dev/null -w 'helper:%{http_code} ' 'http://127.0.0.1:8080/@id/__x00__plugin-vue:export-helper'; "
        "curl -sS -m 8 -o /dev/null -w 'main:%{http_code}\\n' http://127.0.0.1:8080/src/main.js",
        timeout=20,
    )
    text = stdout.read().decode("utf-8", "replace").strip()
    print(i, text)
    if "helper:200" in text and "main:200" in text and "home:200" in text:
        ready = text
        break
client.close()
if not ready:
    raise SystemExit(1)
