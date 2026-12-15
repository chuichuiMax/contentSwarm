#!/usr/bin/env python3
"""103.15 热更 + 103.17 dist-live：扫楼 CSV 导出。"""
from __future__ import annotations

import os
import sys
from pathlib import Path, PurePosixPath

import paramiko

REPO = Path(__file__).resolve().parents[2]
TEST_HOST = "172.16.103.15"
PROD_HOST = "172.16.103.17"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
OUT = Path(__file__).resolve().with_suffix(".out.txt")

FILES = (
    "web/src/utils/downloadCsv.js",
    "web/src/views/admin/BuildingSweepPanel.vue",
)


def run(c: paramiko.SSHClient, cmd: str, timeout: int = 3600) -> str:
    _, o, e = c.exec_command(cmd, timeout=timeout)
    out = o.read().decode("utf-8", errors="replace")
    err = e.read().decode("utf-8", errors="replace")
    if err.strip():
        out = f"{out}\n[stderr]\n{err}".strip()
    return out


def put_web(c: paramiko.SSHClient, root: str, lines: list[str]) -> None:
    sftp = c.open_sftp()
    for rel in FILES:
        local = REPO / rel
        if not local.is_file():
            raise FileNotFoundError(local)
        remote = f"{root}/{PurePosixPath(rel)}"
        run(c, f"mkdir -p '{PurePosixPath(remote).parent}'", timeout=60)
        sftp.put(str(local), remote)
        lines.append(f"PUT {rel} -> {root}")
    sftp.close()


def main() -> int:
    lines: list[str] = []

    tc = paramiko.SSHClient()
    tc.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    tc.connect(TEST_HOST, username="root", password=PASSWORD, timeout=30)
    try:
        put_web(tc, "/srv/contentswarm", lines)
        hits = run(
            tc,
            "grep -c downloadCsv /srv/contentswarm/web/src/views/admin/BuildingSweepPanel.vue",
            timeout=20,
        ).strip()
        vite = run(
            tc,
            "curl -sS -m 10 -o /dev/null -w '%{http_code}' http://127.0.0.1:5173/ || echo down",
            timeout=20,
        ).strip()
        lines.append(f"TEST downloadCsv_refs={hits} vite={vite}")
        ok_test = hits.isdigit() and int(hits) >= 1 and vite in {"200", "304"}
    finally:
        tc.close()

    pc = paramiko.SSHClient()
    pc.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    pc.connect(PROD_HOST, username="root", password=PASSWORD, timeout=30)
    try:
        put_web(pc, "/opt/contentSwarm", lines)
        build_out = run(
            pc,
            "set -e; cd /opt/contentSwarm/web; docker run --rm -v /opt/contentSwarm/web:/web -w /web node:22-alpine "
            "sh -c 'corepack enable && pnpm run build 2>&1'; "
            "rm -rf dist-live.bak; cp -a dist-live dist-live.bak 2>/dev/null || true; "
            "mkdir -p dist-live; rm -rf dist-live/*; cp -a dist/. dist-live/; echo web_build_ok",
            timeout=3600,
        )
        lines.append(build_out[-2500:])
        chunk = run(
            pc,
            "grep -rl '扫楼记录_' /opt/contentSwarm/web/dist-live/assets/*.js 2>/dev/null | head -1",
            timeout=60,
        ).strip()
        index_ok = run(
            pc,
            "test -f /opt/contentSwarm/web/dist-live/index.html && echo index_ok",
            timeout=20,
        ).strip()
        lines.append(f"PROD index={index_ok} sweep_chunk={chunk or '(miss)'}")
        ok_prod = "web_build_ok" in build_out and index_ok == "index_ok" and bool(chunk)
    finally:
        pc.close()

    text = "\n".join(lines)
    OUT.write_text(text, encoding="utf-8")
    print(text)
    return 0 if ok_test and ok_prod else 1


if __name__ == "__main__":
    raise SystemExit(main())