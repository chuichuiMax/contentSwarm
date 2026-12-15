#!/usr/bin/env python3
from __future__ import annotations

import os
import time
from pathlib import Path

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
OUT = Path(__file__).resolve().with_suffix(".out.txt")

SQL = r'''
CREATE TABLE IF NOT EXISTS estate_buildings (
  id VARCHAR(64) PRIMARY KEY,
  code VARCHAR(64) NOT NULL,
  name VARCHAR(120) NOT NULL,
  alias VARCHAR(120) NOT NULL DEFAULT '',
  source VARCHAR(32) NOT NULL DEFAULT 'ERP',
  province VARCHAR(32) NOT NULL DEFAULT '湖南省',
  city VARCHAR(32) NOT NULL DEFAULT '长沙市',
  district VARCHAR(32) NOT NULL DEFAULT '',
  address VARCHAR(255) NOT NULL DEFAULT '',
  attr VARCHAR(32) NOT NULL DEFAULT '重点楼盘',
  type VARCHAR(32) NOT NULL DEFAULT '毛坯',
  company VARCHAR(80) NOT NULL DEFAULT '',
  creator VARCHAR(80) NOT NULL DEFAULT '',
  developer VARCHAR(120) NOT NULL DEFAULT '',
  property_company VARCHAR(120) NOT NULL DEFAULT '暂无资料',
  price_per_sqm VARCHAR(32) NOT NULL DEFAULT '8500',
  design_units INTEGER NOT NULL DEFAULT 0,
  building_units INTEGER NOT NULL DEFAULT 0,
  completed_units INTEGER NOT NULL DEFAULT 0,
  enabled BOOLEAN NOT NULL DEFAULT TRUE,
  created_by VARCHAR(64) NOT NULL,
  created_at TIMESTAMP WITHOUT TIME ZONE,
  updated_at TIMESTAMP WITHOUT TIME ZONE
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_estate_buildings_code ON estate_buildings (code);
CREATE INDEX IF NOT EXISTS ix_estate_buildings_name ON estate_buildings (name);
CREATE INDEX IF NOT EXISTS ix_estate_buildings_enabled ON estate_buildings (enabled);
CREATE INDEX IF NOT EXISTS ix_estate_buildings_created_by ON estate_buildings (created_by);
'''


def run(c, cmd, timeout=90):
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
        raise TimeoutError(cmd[:120])
    return b"".join(chunks).decode("utf-8", "replace")


def main() -> int:
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=PASSWORD, timeout=20)
    try:
        sftp = c.open_sftp()
        with sftp.file("/tmp/estate_buildings.sql", "w") as f:
            f.write(SQL)
        sftp.close()
        out = run(
            c,
            "docker cp /tmp/estate_buildings.sql postgres:/tmp/estate_buildings.sql && "
            "docker exec -i postgres psql -U postgres -d yuxi -f /tmp/estate_buildings.sql && "
            "docker exec postgres psql -U postgres -d yuxi -c "
            "\"\\d+ estate_buildings\"",
            timeout=60,
        )
        # smoke create via API needs auth; just list route existence
        routes = run(
            c,
            "curl -sS -m 10 -o /tmp/estate.json -w 'HTTP %{http_code}\\n' "
            "http://127.0.0.1:5050/api/estate-buildings ; head -c 200 /tmp/estate.json; echo",
            timeout=30,
        )
        text = out + "\n" + routes
        OUT.write_text(text, encoding="utf-8")
        print(text.encode("ascii", "replace").decode("ascii")[-5000:])
        return 0 if "estate_buildings" in out and "HTTP 401" in routes else 1
    finally:
        c.close()


if __name__ == "__main__":
    raise SystemExit(main())
