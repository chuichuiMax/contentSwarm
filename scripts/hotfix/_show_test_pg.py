#!/usr/bin/env python3
"""Print the test host Postgres connection and estate_buildings columns."""
from __future__ import annotations

import os

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"

client = paramiko.SSHClient()
client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
client.connect(HOST, username="root", password=PASSWORD, timeout=20)
_, stdout, stderr = client.exec_command(
    "docker inspect postgres --format '{{range .Config.Env}}{{println .}}{{end}}' | "
    "grep -E '^(POSTGRES_USER|POSTGRES_PASSWORD|POSTGRES_DB)='; "
    "docker port postgres; "
    "docker exec postgres psql -U postgres -d yuxi -c '\\d estate_buildings'",
    timeout=30,
)
print(stdout.read().decode("utf-8", "replace"))
err = stderr.read().decode("utf-8", "replace")
if err.strip():
    print(err[-500:].encode("ascii", "replace").decode())
client.close()
