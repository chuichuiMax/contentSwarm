#!/usr/bin/env python3
"""在 103.15 api-dev 后台续跑 housedetail（依赖 checkpoint）。"""
from __future__ import annotations

import os
import time

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
from pathlib import Path

DATA_ROOT = "/tmp/hunan-loupan-data"
OUT = Path(__file__).resolve().with_suffix(".out.txt")

DETACH_CMD = (
    "docker exec -d api-dev bash -lc "
    f"'python -u /app/scripts/hunan_fang_loupan_pipeline.py "
    f"--steps housedetail --data-root {DATA_ROOT} --delay 0.8 "
    f">> {DATA_ROOT}/pipeline.log 2>&1'"
)


def run(c, cmd: str, timeout=60) -> str:
    _, stdout, stderr = c.exec_command(cmd, timeout=timeout)
    return (stdout.read() + stderr.read()).decode("utf-8", "replace")


def main() -> int:
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=PASSWORD, timeout=20)
    lines: list[str] = []
    try:
        if "No such file" in run(c, f"docker exec api-dev test -f {DATA_ROOT}/hunan-loupan.json && echo OK", timeout=20):
            lines.append("MISSING hunan-loupan.json")
            OUT.write_text("\n".join(lines), encoding="utf-8")
            return 2
        top = run(c, "docker top api-dev 2>/dev/null | grep hunan_fang_loupan_pipeline | grep -v grep", timeout=20).strip()
        if top:
            lines.append("ALREADY_RUNNING")
            lines.append(top)
        else:
            lines.append(run(c, DETACH_CMD, timeout=30))
            time.sleep(5)
            top2 = run(c, "docker top api-dev 2>/dev/null | grep hunan_fang_loupan_pipeline | grep -v grep", timeout=20).strip()
            lines.append(top2 or "(docker top: no hunan line yet)")
            tail = run(c, f"docker exec api-dev tail -n 5 {DATA_ROOT}/pipeline.log", timeout=20)
            lines.append("--- log tail ---")
            lines.append(tail)
            lines.append("STARTED" if top2 or "playwright" in tail or "urllib" in tail else "START_UNCERTAIN")
        time.sleep(3)
        lines.append("--- tail pipeline.log ---")
        lines.append(run(c, f"docker exec api-dev tail -n 8 {DATA_ROOT}/pipeline.log", timeout=20))
        lines.append("--- done count ---")
        lines.append(
            run(
                c,
                "docker exec api-dev python -c \"import json; p='/tmp/hunan-loupan-data/housedetail_by_city/_pipeline_housedetail_done.json'; d=json.load(open(p)); print(len(d))\"",
                timeout=30,
            )
        )
        text = "\n".join(lines)
        OUT.write_text(text, encoding="utf-8")
        print(text)
        return 0 if "STARTED" in text or "ALREADY_RUNNING" in text else 1
    finally:
        c.close()


if __name__ == "__main__":
    raise SystemExit(main())