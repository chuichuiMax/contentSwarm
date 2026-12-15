#!/usr/bin/env python3
from __future__ import annotations

import json
import os

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
REMOTE_PATH = "/tmp/hunan-loupan-data/housedetail_by_city/_pipeline_housedetail_done.json"


def main() -> int:
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=PASSWORD, timeout=20)
    try:
        ls_cmd = "docker exec api-dev sh -c 'ls -la /tmp/hunan-loupan-data 2>&1 | head -40'"
        _, ls_out, _ = c.exec_command(ls_cmd, timeout=30)
        listing = ls_out.read().decode("utf-8", "replace")
        print("--- /tmp/hunan-loupan-data ---")
        print(listing)

        cmd = f"docker exec api-dev cat {REMOTE_PATH}"
        _, stdout, stderr = c.exec_command(cmd, timeout=120)
        raw = stdout.read()
        err = stderr.read().decode("utf-8", "replace")
        if err and not raw:
            print(err)
            return 1
        text = raw.decode("utf-8", "replace")
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            print(text[:8000])
            return 0

        if isinstance(data, dict):
            keys = list(data.keys())
            print(f"keys: {keys}")
            for k in ("total", "done", "failed", "skipped", "updated_at", "last_id", "last_loupan_id"):
                if k in data:
                    print(f"{k}: {data[k]}")
            done_list = data.get("done") or data.get("done_ids") or data.get("completed")
            if isinstance(done_list, list):
                print(f"done_list_count: {len(done_list)}")
            elif isinstance(data, dict) and all(isinstance(v, (str, int, bool, type(None))) for v in data.values()):
                for k, v in sorted(data.items(), key=lambda x: str(x[0]))[:30]:
                    print(f"  {k}: {v}")
                if len(data) > 30:
                    print(f"  ... ({len(data)} top-level keys total)")
            else:
                # likely map id -> bool or metadata
                if len(data) <= 20:
                    print(json.dumps(data, ensure_ascii=False, indent=2)[:12000])
                else:
                    sample = dict(list(data.items())[:5])
                    print("sample entries:")
                    print(json.dumps(sample, ensure_ascii=False, indent=2))
                    print(f"... total keys: {len(data)}")
                    true_count = sum(1 for v in data.values() if v is True or v == "ok")
                    if true_count:
                        print(f"truthy/done-like values: {true_count}")
        elif isinstance(data, list):
            print(f"done_ids: {len(data)}")
            print("first:", data[:5])
            print("last:", data[-5:])
        else:
            print(text[:4000])
        return 0
    finally:
        c.close()


if __name__ == "__main__":
    raise SystemExit(main())