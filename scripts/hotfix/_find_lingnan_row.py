#!/usr/bin/env python3
"""Search every text column for the Lingnan sweep record."""
from __future__ import annotations

import os

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
REMOTE = r"""
docker exec postgres psql -U postgres -d yuxi -c "SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY 1;"
docker exec postgres psql -U postgres -d yuxi -c "SELECT id, name, code FROM estate_buildings WHERE name LIKE '%岭南%';"
"""

client = paramiko.SSHClient()
client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
client.connect(HOST, username="root", password=PASSWORD, timeout=20)
_, stdout, stderr = client.exec_command(REMOTE, timeout=40)
out = stdout.read().decode("utf-8", "replace")
print(out.encode("ascii", "replace").decode())
err = stderr.read().decode("utf-8", "replace")
if err.strip():
    print(err[-400:].encode("ascii", "replace").decode())
client.close()
