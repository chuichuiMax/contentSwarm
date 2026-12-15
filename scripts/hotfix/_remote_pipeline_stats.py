#!/usr/bin/env python3
from __future__ import annotations

import os
import tempfile
from pathlib import Path

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
SCRIPT = Path(__file__).with_name("_pipeline_stats_inline.py")


def main() -> int:
    inline = Path(__file__).resolve().parent / "_pipeline_stats_body.py"
    if not inline.is_file():
        inline.write_text(
            '''import json
from pathlib import Path
root = Path("/tmp/hunan-loupan-data")
loupan = json.loads((root / "hunan-loupan.json").read_text(encoding="utf-8"))
active = [r for r in loupan if not r.get("deleted")]
detail_dir = root / "housedetail_by_city"
done = set(json.loads((detail_dir / "_pipeline_housedetail_done.json").read_text(encoding="utf-8")))
fail_p = detail_dir / "_pipeline_housedetail_fail.jsonl"
fails = fail_p.read_text(encoding="utf-8").strip().splitlines() if fail_p.is_file() else []
city_rows = sum(len(json.loads(p.read_text(encoding="utf-8"))) for p in detail_dir.glob("*.json") if not p.name.startswith("_"))
lr = json.loads((root / "_pipeline_last_run.json").read_text(encoding="utf-8")) if (root / "_pipeline_last_run.json").is_file() else {}
remaining = sum(1 for r in active if str(r.get("id")) not in done)
print(f"名单总数: {len(loupan)}")
print(f"未删除: {len(active)} | 已标记删除: {len(loupan)-len(active)}")
print(f"housedetail 已完成 ID 数: {len(done)}")
print(f"待抓取（未删除且未在 done）: {remaining}")
print(f"失败记录行数: {len(fails)}")
print(f"分城市 JSON 行数合计: {city_rows}")
print(f"_pipeline_last_run.json: {json.dumps(lr, ensure_ascii=False)}")
''',
            encoding="utf-8",
        )
        inline = Path(__file__).resolve().parent / "_pipeline_stats_body.py"

    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=PASSWORD, timeout=20)
    try:
        remote = "/tmp/_pipeline_stats_body.py"
        sftp = c.open_sftp()
        sftp.put(str(inline), remote)
        sftp.close()
        _, stdout, stderr = c.exec_command(f"docker cp {remote} api-dev:/tmp/_pipeline_stats_body.py && docker exec api-dev python /tmp/_pipeline_stats_body.py", timeout=120)
        print(stdout.read().decode("utf-8", "replace"))
        err = stderr.read().decode("utf-8", "replace")
        if err.strip():
            print(err)
        return 0
    finally:
        c.close()


if __name__ == "__main__":
    raise SystemExit(main())