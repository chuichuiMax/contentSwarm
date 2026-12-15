#!/usr/bin/env python3
"""103.15：跑 match-excel，归档到 data/loupan 并拉回本机桌面。"""
from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path

import paramiko

REPO = Path(__file__).resolve().parents[2]
HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
HOST_LOU = "/srv/contentswarm/data/loupan"
CONTAINER_DATA = "/tmp/hunan-loupan-data"
EXCEL_NAME = "楼盘管理-房天下ERP模糊关联-pipeline.xlsx"
LOCAL_DIR = Path(r"C:\Users\10533\Desktop\楼盘")
OUT = Path(__file__).resolve().with_suffix(".out.txt")

DEPLOY_FILES = [
    ("backend/scripts/hunan_fang_loupan_pipeline.py", "/app/scripts/hunan_fang_loupan_pipeline.py"),
    (
        "backend/package/yuxi/services/fang_erp_fuzzy_match.py",
        "/app/package/yuxi/services/fang_erp_fuzzy_match.py",
    ),
]


def run(c: paramiko.SSHClient, cmd: str, timeout: int = 600) -> str:
    _, o, e = c.exec_command(cmd, timeout=timeout)
    out = o.read().decode("utf-8", errors="replace")
    err = e.read().decode("utf-8", errors="replace")
    if err.strip():
        out = f"{out}\n[stderr]\n{err}".strip()
    return out


def main() -> int:
    lines: list[str] = []
    stamp = datetime.now().strftime("%Y%m%d-%H%M")
    local_copy = LOCAL_DIR / f"楼盘管理-房天下ERP模糊关联-{stamp}.xlsx"

    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=PASSWORD, timeout=30)
    try:
        # 容器内若无详情目录，从主机归档同步一份
        detail_probe = run(
            c,
            f"docker exec api-dev bash -lc 'test -d {CONTAINER_DATA}/housedetail_by_city && "
            f"ls {CONTAINER_DATA}/housedetail_by_city/*.json 2>/dev/null | wc -l'",
            timeout=60,
        ).strip()
        lines.append(f"container_detail_json_count={detail_probe}")
        if not detail_probe.isdigit() or int(detail_probe) < 1:
            lines.append(
                run(
                    c,
                    f"mkdir -p {HOST_LOU} && docker exec api-dev mkdir -p {CONTAINER_DATA} && "
                    f"test -d {HOST_LOU}/housedetail_by_city && "
                    f"docker cp {HOST_LOU}/housedetail_by_city api-dev:{CONTAINER_DATA}/ || true",
                    timeout=300,
                )
            )
            detail_probe = run(
                c,
                f"docker exec api-dev bash -lc 'ls {CONTAINER_DATA}/housedetail_by_city/*.json 2>/dev/null | wc -l'",
                timeout=60,
            ).strip()
            lines.append(f"after_sync_detail_json_count={detail_probe}")

        sftp = c.open_sftp()
        for rel, container_path in DEPLOY_FILES:
            local = REPO / rel
            remote = f"/srv/contentswarm/{rel.replace(chr(92), '/')}"
            run(c, f"mkdir -p '{Path(remote).parent.as_posix()}'", timeout=30)
            sftp.put(str(local), remote)
            run(c, f"docker cp '{remote}' api-dev:{container_path}", timeout=45)
            lines.append(f"PUT {rel}")
        sftp.close()

        match_out = run(
            c,
            f"docker exec api-dev python -u /app/scripts/hunan_fang_loupan_pipeline.py "
            f"--steps match-excel --data-root {CONTAINER_DATA}",
            timeout=600,
        )
        lines.append(match_out)

        run(
            c,
            f"docker cp api-dev:{CONTAINER_DATA}/{EXCEL_NAME} {HOST_LOU}/{EXCEL_NAME}",
            timeout=120,
        )
        host_xlsx = f"{HOST_LOU}/{EXCEL_NAME}"
        size = run(c, f"stat -c '%s' '{host_xlsx}' 2>/dev/null || echo 0", timeout=20).strip()
        lines.append(f"host_xlsx_bytes={size}")

        LOCAL_DIR.mkdir(parents=True, exist_ok=True)
        sftp = c.open_sftp()
        sftp.get(host_xlsx, str(local_copy))
        # 同时覆盖一份无时间戳的 pipeline 名，便于对比
        sftp.get(host_xlsx, str(LOCAL_DIR / EXCEL_NAME))
        sftp.close()
        lines.append(f"LOCAL={local_copy}")

        meta = run(
            c,
            f"docker exec api-dev cat {CONTAINER_DATA}/_pipeline_last_run.json 2>/dev/null || echo '{{}}'",
            timeout=30,
        )
        try:
            report = json.loads(meta)
            lines.append(
                "match_stats="
                + json.dumps(report.get("results", {}).get("match-excel", {}), ensure_ascii=False)
            )
        except json.JSONDecodeError:
            lines.append("match_stats=(parse failed)")
    finally:
        c.close()

    text = "\n".join(lines)
    OUT.write_text(text, encoding="utf-8")
    print(text)
    ok = local_copy.is_file() and local_copy.stat().st_size > 5000
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())