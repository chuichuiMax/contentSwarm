#!/usr/bin/env python3
"""Copy the image's Vite launcher into the stopped web-dev container."""
from __future__ import annotations

import os
import time

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"

REMOTE = r"""
set -eu
echo "status $(docker inspect web-dev --format '{{.State.Status}}')"
echo "image $(docker inspect web-dev --format '{{.Config.Image}}')"
docker diff web-dev | awk '/vite/ || /main\.js/ || /vite\.config/ {print}' | head -n 40
echo "diff_count $(docker diff web-dev | wc -l)"
cid=$(docker create --entrypoint true "$(docker inspect web-dev --format '{{.Config.Image}}')")
docker cp "$cid:/app/node_modules/.bin/vite" /tmp/vite.bin.clean
docker rm "$cid" >/dev/null
python3 - <<'PY'
raw=open("/tmp/vite.bin.clean","rb").read()
print("clean_size", len(raw), "markers", any(x in raw for x in (b"GHOST_OK", b"_lilith", b"FORCE_S0_OK")))
text=raw.decode("utf-8","replace").splitlines()
print("clean_lines", len(text))
for i,line in enumerate(text[:25],1):
    print(f"c{i}:{line[:140]!r}")
PY
docker cp web-dev:/app/node_modules/.bin/vite /tmp/vite.bin.bad || true
python3 - <<'PY'
import os
path="/tmp/vite.bin.bad"
print("bad_exists", os.path.exists(path), "bad_size", os.path.getsize(path) if os.path.exists(path) else 0)
if os.path.exists(path):
    raw=open(path,"rb").read()
    print("bad_markers", any(x in raw for x in (b"GHOST_OK", b"_lilith", b"FORCE_S0_OK")))
    text=raw.decode("utf-8","replace").splitlines()
    print("bad_lines", len(text))
    for i,line in enumerate(text[:25],1):
        print(f"b{i}:{line[:140]!r}")
PY
docker cp /tmp/vite.bin.clean web-dev:/app/node_modules/.bin/vite
docker start web-dev >/dev/null
echo started
"""

client = paramiko.SSHClient()
client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
client.connect(HOST, username="root", password=PASSWORD, timeout=20)
_, stdout, stderr = client.exec_command(REMOTE, timeout=90)
print(stdout.read().decode("utf-8", "replace").encode("ascii", "replace").decode())
err = stderr.read().decode("utf-8", "replace")
if err.strip():
    print("ERR", err[-1000:].encode("ascii", "replace").decode())

ready = ""
for i in range(20):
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
