#!/usr/bin/env python3
"""在 103.15 api-dev 执行 import-estate（可独立于 housedetail 增量导入）。"""
from __future__ import annotations

import os
import time
from pathlib import Path

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
DATA_ROOT = "/tmp/hunan-loupan-data"
LOG = f"{DATA_ROOT}/pipeline-import-estate.log"
OUT = Path(__file__).resolve().with_suffix(".out.txt")

DETACH_CMD = (
    "docker exec -d api-dev bash -lc "
    f"'python -u /app/scripts/hunan_fang_loupan_pipeline.py "
    f"--steps import-estate --data-root {DATA_ROOT} "
    f">> {LOG} 2>&1'"
)


def run(c, cmd: str, timeout=120) -> str:
    _, stdout, stderr = c.exec_command(cmd, timeout=timeout)
    return (stdout.read() + stderr.read()).decode("utf-8", "replace")


def main() -> int:
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=PASSWORD, timeout=20)
    lines: list[str] = []
    try:
        lines.append(run(c, f"docker exec api-dev test -f {DATA_ROOT}/hunan-loupan.json && echo data_ok", timeout=20))
        housedetail = run(
            c,
            "docker top api-dev 2>/dev/null | grep hunan_fang_loupan_pipeline | grep -v grep",
            timeout=20,
        ).strip()
        if housedetail:
            lines.append("housedetail_still_running (import uses current city json snapshot)")
            lines.append(housedetail)

        imp = run(
            c,
            "docker top api-dev 2>/dev/null | grep import-estate | grep hunan_fang",
            timeout=20,
        ).strip()
        if not imp:
            imp = run(
                c,
                "docker top api-dev 2>/dev/null | grep 'steps import-estate' | grep -v grep",
                timeout=20,
            ).strip()
        if imp:
            lines.append("ALREADY_RUNNING import-estate")
            lines.append(imp)
        else:
            lines.append(run(c, DETACH_CMD, timeout=30))
            time.sleep(4)
            lines.append(
                run(
                    c,
                    "docker top api-dev 2>/dev/null | grep hunan_fang_loupan_pipeline | grep -v grep",
                    timeout=20,
                ).strip()
            )
            lines.append("STARTED import-estate")

        time.sleep(8)
        lines.append("--- tail import log ---")
        lines.append(run(c, f"docker exec api-dev tail -n 20 {LOG} 2>&1", timeout=30))
        lines.append("--- _pipeline_last_run.json ---")
        lines.append(
            run(c, f"docker exec api-dev cat {DATA_ROOT}/_pipeline_last_run.json 2>&1", timeout=20)
        )
        text = "\n".join(lines)
        OUT.write_text(text, encoding="utf-8")
        print(text)
        ok = "inserted" in text.lower() or "STARTED" in text or "ALREADY_RUNNING" in text
        return 0 if ok else 1
    finally:
        c.close()


if __name__ == "__main__":
    raise SystemExit(main())