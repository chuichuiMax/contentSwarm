#!/usr/bin/env python3
"""Recreate web-dev so the tampered container filesystem is discarded."""
from __future__ import annotations

import os
import time

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"

REMOTE = r"""
set -eu
cd /srv/contentswarm
echo "host_markers $(grep -R -l -E 'GHOST_OK|_lilith|FORCE_S0_OK|_vg_src' web/src web/vite.config.js web/index.html 2>/dev/null | wc -l)"
cid=$(docker create --entrypoint true yuxi-web:0.7.0)
docker cp "$cid:/app/node_modules/.pnpm/vite@8.0.11_@types+node@25.6.0_esbuild@0.28.1_less@4.6.4_terser@5.46.2_yaml@2.8.3/node_modules/vite/bin/vite.js" /tmp/vite.js.image
docker rm "$cid" >/dev/null
python3 - <<'PY'
raw=open("/tmp/vite.js.image","rb").read()
print("image_vite_js", len(raw), "bad", any(x in raw for x in (b"_vg_src", b"GHOST_OK", b"_lilith", b"FORCE_S0_OK")))
PY
docker compose up -d --no-deps --force-recreate web
echo "recreated $(docker inspect web-dev --format '{{.State.Status}}')"
"""

client = paramiko.SSHClient()
client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
client.connect(HOST, username="root", password=PASSWORD, timeout=20)
_, stdout, stderr = client.exec_command(REMOTE, timeout=120)
print(stdout.read().decode("utf-8", "replace").encode("ascii", "replace").decode())
err = stderr.read().decode("utf-8", "replace")
if err.strip():
    print("ERR", err[-1200:].encode("ascii", "replace").decode())

ready = ""
for i in range(25):
    time.sleep(2)
    _, stdout, _ = client.exec_command(
        "docker inspect web-dev --format '{{.State.Status}}'; "
        "curl -sS -m 8 -o /dev/null -w 'home:%{http_code} ' http://127.0.0.1:8080/; "
        "curl -sS -m 8 -o /dev/null -w 'helper:%{http_code} ' 'http://127.0.0.1:8080/@id/__x00__plugin-vue:export-helper'; "
        "curl -sS -m 8 -o /dev/null -w 'main:%{http_code}\\n' http://127.0.0.1:8080/src/main.js || true",
        timeout=20,
    )
    text = stdout.read().decode("utf-8", "replace").strip()
    print(i, text.encode("ascii", "replace").decode())
    if "helper:200" in text and "main:200" in text and "home:200" in text:
        ready = text
        break
client.close()
if not ready:
    raise SystemExit(1)
