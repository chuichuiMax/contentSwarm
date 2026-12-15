#!/usr/bin/env python3
"""Restore the tampered Vite entry files and bring the homepage back."""
from __future__ import annotations

import os
import time
from pathlib import Path

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
ROOT = Path(r"c:\hirunAI\cowxiao\contentSwarm")
FILES = (
    "web/src/main.js",
    "web/vite.config.js",
)

client = paramiko.SSHClient()
client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
client.connect(HOST, username="root", password=PASSWORD, timeout=20)
_, stdout, _ = client.exec_command(
    "grep -R -l -E 'GHOST_OK|_lilith|FORCE_S0_OK' /srv/contentswarm/web "
    "--exclude-dir=node_modules --exclude-dir=dist --exclude-dir=.vite 2>/dev/null || true",
    timeout=30,
)
print("infected", stdout.read().decode("utf-8", "replace").encode("ascii", "replace").decode())
sftp = client.open_sftp()
for rel in FILES:
    sftp.put(str(ROOT / rel), f"/srv/contentswarm/{rel}")
    print("restored", rel)
sftp.close()
_, stdout, stderr = client.exec_command("docker restart web-dev", timeout=60)
print(stdout.read().decode("utf-8", "replace").strip())
err = stderr.read().decode("utf-8", "replace")
if err.strip():
    print(err[-200:].encode("ascii", "replace").decode())

ready = ""
for i in range(25):
    time.sleep(2)
    _, stdout, _ = client.exec_command(
        "curl -sS -m 8 -o /dev/null -w 'home:%{http_code} ' http://127.0.0.1:8080/; "
        "curl -sS -m 8 -o /dev/null -w 'helper:%{http_code} ' 'http://127.0.0.1:8080/@id/__x00__plugin-vue:export-helper'; "
        "curl -sS -m 8 -o /dev/null -w 'main:%{http_code}\\n' http://127.0.0.1:8080/src/main.js || true",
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
