#!/usr/bin/env python3
"""Upload Excel map + sync script; refresh estate_buildings ERP linkage and DB counts."""

from __future__ import annotations

import argparse
import json
import os
import time
from pathlib import Path

import paramiko

REPO = Path(__file__).resolve().parents[2]
ENV_HOST = {
    "test": ("172.16.103.15", "/srv/contentswarm"),
    "prod": ("172.16.103.17", "/opt/contentSwarm"),
}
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


def _password() -> str:
    direct = os.environ.get("DEPLOY_SSH_PASSWORD", "").strip()
    if direct:
        return direct
    for p in (REPO / ".deploy" / "10317.password", REPO / ".deploy" / "prod.password"):
        if p.is_file():
            return p.read_text(encoding="utf-8").strip()
    return "Hirun2026@"


def sync_on_host(host: str, *, dry_run: bool) -> str:
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(host, username="root", password=_password(), timeout=20)
    try:
        sftp = client.open_sftp()
        sftp.put(str(SYNC_SCRIPT), "/tmp/sync_estate_erp_project_counts.py")
        sftp.put(str(REPO / "backend" / "data" / "_estate_fang_erp_map.json"), "/tmp/estate_fang_erp_map.json")
        sftp.close()
        flags = "--map /tmp/estate_fang_erp_map.json"
        if dry_run:
            flags += " --dry-run"
        cmd = (
            "docker cp /tmp/sync_estate_erp_project_counts.py api-dev:/tmp/sync_estate_erp_project_counts.py && "
            "docker cp /tmp/estate_fang_erp_map.json api-dev:/tmp/estate_fang_erp_map.json && "
            f"docker exec -w /app api-dev python /tmp/sync_estate_erp_project_counts.py {flags}"
        )
        return run(client, cmd, timeout=900)
    finally:
        client.close()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("env", nargs="?", choices=("test", "prod", "both"), default="both")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--xlsx", type=Path, default=XLSX)
    args = parser.parse_args()

    xlsx = args.xlsx
    if not xlsx.is_file():
        raise SystemExit(f"missing {xlsx}")
    tmp_map = REPO / "backend" / "data" / "_estate_fang_erp_map.json"
    export_map_json(xlsx, tmp_map)
    n_fang = len(json.loads(tmp_map.read_text(encoding="utf-8")))
    print(f"map_fang_codes={n_fang} from {xlsx}")

    targets = ("test", "prod") if args.env == "both" else (args.env,)
    chunks: list[str] = []
    for key in targets:
        host, _ = ENV_HOST[key]
        print(f">>> sync {key} {host} dry_run={args.dry_run}")
        out = sync_on_host(host, dry_run=args.dry_run)
        chunks.append(f"=== {key} {host} ===\n{out}\n")
        print(out)
    OUT.write_text("".join(chunks), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())