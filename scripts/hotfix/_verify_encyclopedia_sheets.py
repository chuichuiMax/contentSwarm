#!/usr/bin/env python3
from __future__ import annotations

import os

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
BASE = "http://127.0.0.1:8080/public/encyclopedia/819a4d39-cf45-40e6-838a-35f744f78c61"
CMD = f"""
python3 - <<'PY'
import hashlib, urllib.request
base = "{BASE}"
expected = {{
    "1": "32a37f278b3096e295d20bedfca2dbff9337d2c42c8a38dc28536b0721fd3426",
    "2": "bffc1e3af4ffaf90f1e32057358cb980ae6e5ed7577f0fbceb9ce713571bf4b0",
    "3": "5a2cf434ae8eb310e78d3e8c3f11381bec0e254f9d183dff34a7d82df4596a75",
    "4": "bfd57af2fbffd0c387e922093f455e28ab7a53837206a09ea29c161e0002b8b6",
}}
for index, digest in expected.items():
    url = f"{{base}}/{{index}}-20261208.png"
    data = urllib.request.urlopen(url, timeout=20).read()
    got = hashlib.sha256(data).hexdigest()
    print(index, len(data), got == digest, data[:8])
PY
"""


def main() -> None:
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(HOST, username="root", password=PASSWORD, timeout=20)
    _, stdout, stderr = client.exec_command(CMD, timeout=40)
    print(stdout.read().decode("utf-8", "replace"))
    err = stderr.read().decode("utf-8", "replace")
    if err.strip():
        print(err[-800:])
    client.close()


if __name__ == "__main__":
    main()
