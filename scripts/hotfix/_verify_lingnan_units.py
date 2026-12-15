#!/usr/bin/env python3
from __future__ import annotations

import os

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
URL = "http://127.0.0.1:8080/public/estate-units/fede4cb1-ca9f-4fe1-88cf-fd926f667e9f/1.png"


def main() -> None:
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(HOST, username="root", password=PASSWORD, timeout=20)
    _, stdout, _ = client.exec_command(
        f"curl -sS -m 15 -o /tmp/unit1.png -w 'img %{{http_code}} %{{size_download}}\\n' {URL}; "
        "python3 -c \"print(open('/tmp/unit1.png','rb').read()[:8])\"; "
        "curl -sS -m 15 -o /tmp/detail.vue -w 'view %{{http_code}}\\n' http://127.0.0.1:8080/src/views/admin/BuildingDetailView.vue; "
        "grep -c unit-photo /tmp/detail.vue",
        timeout=25,
    )
    print(stdout.read().decode("utf-8", "replace").encode("ascii", "replace").decode())
    client.close()


if __name__ == "__main__":
    main()
