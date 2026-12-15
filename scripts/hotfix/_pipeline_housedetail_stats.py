#!/usr/bin/env python3
from __future__ import annotations

import json
import os

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
ROOT = "/tmp/hunan-loupan-data"


def run(c, cmd: str, timeout=60) -> str:
    _, stdout, stderr = c.exec_command(cmd, timeout=timeout)
    out = stdout.read().decode("utf-8", "replace")
    err = stderr.read().decode("utf-8", "replace")
    return out or err


def main() -> int:
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=PASSWORD, timeout=20)
    try:
        py = r"""
import json
from pathlib import Path
root = Path("/tmp/hunan-loupan-data")
loupan = json.loads((root / "hunan-loupan.json").read_text(encoding="utf-8"))
active = [r for r in loupan if not r.get("deleted")]
deleted = len(loupan) - len(active)
detail_dir = root / "housedetail_by_city"
done_path = detail_dir / "_pipeline_housedetail_done.json"
done = set(json.loads(done_path.read_text(encoding="utf-8"))) if done_path.is_file() else set()
fail_path = detail_dir / "_pipeline_housedetail_fail.jsonl"
fail_lines = fail_path.read_text(encoding="utf-8").strip().splitlines() if fail_path.is_file() else []
city_files = sorted(p for p in detail_dir.glob("*.json") if not p.name.startswith("_"))
city_rows = 0
for p in city_files:
    rows = json.loads(p.read_text(encoding="utf-8"))
    if isinstance(rows, list):
        city_rows += len(rows)
last_run = {}
lrp = root / "_pipeline_last_run.json"
if lrp.is_file():
    last_run = json.loads(lrp.read_text(encoding="utf-8"))
print("hunan_loupan_total", len(loupan))
print("hunan_loupan_active", len(active))
print("hunan_loupan_deleted", deleted)
print("housedetail_done_ids", len(done))
print("housedetail_remaining_active", sum(1 for r in active if str(r.get("id")) not in done))
print("housedetail_fail_lines", len(fail_lines))
print("city_json_files", len(city_files))
print("city_json_rows_sum", city_rows)
print("last_run", json.dumps(last_run, ensure_ascii=False))
if fail_lines:
    print("fail_tail", fail_lines[-1][:500])
"""
        cmd = "docker exec api-dev python -c " + json.dumps(py)
        print(run(c, cmd, timeout=90))
        print("--- housedetail_by_city ls ---")
        print(run(c, f"docker exec api-dev ls -la {ROOT}/housedetail_by_city | head -25", timeout=30))
        return 0
    finally:
        c.close()


if __name__ == "__main__":
    raise SystemExit(main())