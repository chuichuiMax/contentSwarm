#!/usr/bin/env python3
"""停止 103.15 api-dev 内湖南房天下流水线爬取进程。"""
from __future__ import annotations

import os
import time
from pathlib import Path

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
OUT = Path(__file__).resolve().with_suffix(".out.txt")
GREP = "hunan_fang_loupan_pipeline"


def run(c, cmd: str, timeout=60) -> str:
    _, stdout, stderr = c.exec_command(cmd, timeout=timeout)
    return (stdout.read() + stderr.read()).decode("utf-8", "replace")


def pipeline_lines(c) -> str:
    return run(
        c,
        f"docker top api-dev 2>/dev/null | grep {GREP} | grep -v grep || true",
        timeout=30,
    ).strip()


def main() -> int:
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=PASSWORD, timeout=20)
    lines: list[str] = []
    try:
        before = pipeline_lines(c)
        lines.append(f"BEFORE: {before or '(none)'}")
        run(
            c,
            f"docker exec api-dev bash -lc 'pkill -f {GREP} 2>/dev/null; exit 0'",
            timeout=30,
        )
        run(c, f"pkill -f {GREP} 2>/dev/null; exit 0", timeout=30)
        time.sleep(1.5)
        after = pipeline_lines(c)
        lines.append(f"AFTER: {after or '(none)'}")
        lines.append(
            run(
                c,
                "docker exec api-dev tail -n 3 /tmp/hunan-loupan-data/pipeline.log 2>&1 || true",
                timeout=20,
            ).strip()
        )
        py_top = run(
            c,
            "docker top api-dev 2>/dev/null | grep python | grep -v grep || true",
            timeout=30,
        ).strip()
        lines.append(f"api-dev python (other): {py_top or '(none)'}")
        OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print("\n".join(lines))
        return 0 if not after else 1
    finally:
        c.close()


if __name__ == "__main__":
    raise SystemExit(main())