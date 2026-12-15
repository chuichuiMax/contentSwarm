#!/usr/bin/env python3
"""Upload Excel map + sync script; refresh estate_buildings counts on test server."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
REPO = Path(__file__).resolve().parents[2]
XLSX = Path(r"C:\Users\10533\Desktop\楼盘\楼盘管理-（核对部分）.xlsx")
SYNC_SCRIPT = REPO / "backend" / "scripts" / "sync_estate_erp_project_counts.py"
OUT = Path(__file__).resolve().with_suffix(".out.txt")


def run(c, cmd: str, timeout: int = 300) -> str:
    chan = c.get_transport().open_session()
    chan.settimeout(timeout)
    chan.exec_command(cmd)
    chunks: list[bytes] = []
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
    return b"".join(chunks).decode("utf-8", "replace")


def export_map_json(xlsx: Path, out_json: Path) -> None:
    import openpyxl

    wb = openpyxl.load_workbook(xlsx, read_only=True, data_only=True)
    ws = wb["已关联"]
    rows = ws.iter_rows(values_only=True)
    header = next(rows)
    col = {str(h).strip(): i for i, h in enumerate(header) if h}
    fi, ei = col["房天下编码"], col["ERP编码"]
    acc: dict[str, set[str]] = {}
    for row in rows:
        if not row:
            continue
        fang = str(row[fi] or "").strip().upper()
        erp = str(row[ei] or "").strip().upper()
        if not fang or not erp:
            continue
        acc.setdefault(fang, set()).add(erp)
    wb.close()
    payload = {k: sorted(v) for k, v in sorted(acc.items())}
    out_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> int:
    if not XLSX.is_file():
        raise SystemExit(f"missing {XLSX}")
    tmp_map = REPO / "backend" / "data" / "_estate_fang_erp_map.json"
    export_map_json(XLSX, tmp_map)

    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(HOST, username="root", password=PASSWORD, timeout=20)
    try:
        sftp = client.open_sftp()
        sftp.put(str(SYNC_SCRIPT), "/tmp/sync_estate_erp_project_counts.py")
        sftp.put(str(tmp_map), "/tmp/estate_fang_erp_map.json")
        if XLSX.is_file():
            sftp.put(str(XLSX), "/tmp/estate_match.xlsx")
        sftp.close()
        out = run(
            client,
            "docker cp /tmp/sync_estate_erp_project_counts.py api-dev:/tmp/sync_estate_erp_project_counts.py && "
            "docker cp /tmp/estate_fang_erp_map.json api-dev:/tmp/estate_fang_erp_map.json && "
            "docker exec -w /app api-dev python /tmp/sync_estate_erp_project_counts.py "
            "--map /tmp/estate_fang_erp_map.json --dry-run && "
            "docker exec -w /app api-dev python /tmp/sync_estate_erp_project_counts.py "
            "--map /tmp/estate_fang_erp_map.json",
            timeout=600,
        )
        OUT.write_text(out, encoding="utf-8")
        print(out)
    finally:
        client.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())