#!/usr/bin/env python3
from __future__ import annotations

import os
from pathlib import Path

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
PDF = Path(r"C:\Users\10533\Desktop\鸿扬百科资料\鸿扬百科资料\20260617鸿扬家装基础材料介绍(确认版).pdf")
PROBE = Path(__file__).with_name("_probe_material_pdf.py")


def main() -> None:
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(HOST, username="root", password=PASSWORD, timeout=20)
    sftp = client.open_sftp()
    sftp.put(str(PDF), "/tmp/material.pdf")
    sftp.put(str(PROBE), "/tmp/_probe_material_pdf.py")
    sftp.close()
    _, stdout, stderr = client.exec_command(
        "docker cp /tmp/material.pdf api-dev:/tmp/material.pdf && "
        "docker cp /tmp/_probe_material_pdf.py api-dev:/tmp/_probe_material_pdf.py && "
        "docker exec -w /app api-dev python /tmp/_probe_material_pdf.py",
        timeout=60,
    )
    print(stdout.read().decode("utf-8", "replace"))
    err = stderr.read().decode("utf-8", "replace")
    if err.strip():
        print(err[-800:])
    client.close()


if __name__ == "__main__":
    main()
