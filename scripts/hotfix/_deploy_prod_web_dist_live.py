#!/usr/bin/env python3
"""生产 103.17：同步楼盘管理/百科相关 web 源码并 pnpm build → dist-live。"""
from __future__ import annotations

import sys
import time
from pathlib import Path, PurePosixPath

import paramiko

REPO = Path(__file__).resolve().parents[2]
HOST = "172.16.103.17"
BASE = "/opt/contentSwarm"
OUT = Path(__file__).resolve().with_suffix(".out.txt")

WEB_FILES = (
    "web/src/apis/encyclopedia_api.js",
    "web/src/apis/estate_building_api.js",
    "web/src/components/shared/ClassicFolderIcon.vue",
    "web/src/components/shared/ImageTapPreview.vue",
    "web/src/composables/useImageTapPreview.js",
    "web/src/constants/adminPlatformNav.js",
    "web/src/data/adminPlatformSeed.js",
    "web/src/layouts/AppLayout.vue",
    "web/src/router/index.js",
    "web/src/utils/adminPlatformBundle.js",
    "web/src/utils/adminPlatformBundleSync.js",
    "web/src/utils/adminPlatformStore.js",
    "web/src/utils/assetUrl.js",
    "web/src/utils/clipboard.js",
    "web/src/views/EncyclopediaShareView.vue",
    "web/src/views/admin/BuildingDetailView.vue",
    "web/src/views/admin/BuildingManageView.vue",
    "web/src/views/admin/BuildingSweepPanel.vue",
    "web/src/views/admin/BuildingUnitFolderView.vue",
    "web/src/views/admin/BuildingUnitGalleryView.vue",
    "web/src/views/admin/EncyclopediaOutlineView.vue",
    "web/src/views/admin/HongyangEncyclopediaView.vue",
    "web/src/views/admin/ProductSolutionView.vue",
)


def _pw() -> str:
    import os

    direct = os.environ.get("DEPLOY_SSH_PASSWORD", "").strip()
    if direct:
        return direct
    for p in (
        REPO / ".deploy" / "10317.password",
        Path(__file__).resolve().parent / "10317.password",
    ):
        if p.is_file():
            return p.read_text(encoding="utf-8").strip()
    return "Hirun2026@"


def run(c: paramiko.SSHClient, cmd: str, timeout: int = 3600) -> str:
    _, o, e = c.exec_command(cmd, timeout=timeout)
    out = o.read().decode("utf-8", errors="replace")
    err = e.read().decode("utf-8", errors="replace")
    if err.strip():
        out = f"{out}\n[stderr]\n{err}".strip()
    return out


def main() -> int:
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=_pw(), timeout=30)
    lines: list[str] = []
    try:
        sftp = c.open_sftp()
        for rel in WEB_FILES:
            src = REPO / rel
            if not src.is_file():
                print(f"missing {src}", file=sys.stderr)
                return 1
            remote = f"{BASE}/{PurePosixPath(rel)}"
            run(c, f"mkdir -p '{PurePosixPath(remote).parent}'", timeout=60)
            sftp.put(str(src), remote)
            lines.append(f"PUT {rel}")
        sftp.close()

        lines.append(">>> pnpm build")
        build_out = run(
            c,
            f"set -e; cd {BASE}/web; docker run --rm -v {BASE}/web:/web -w /web node:22-alpine "
            "sh -c 'corepack enable && pnpm run build 2>&1'; "
            "rm -rf dist-live.bak; cp -a dist-live dist-live.bak 2>/dev/null || true; "
            "mkdir -p dist-live; rm -rf dist-live/*; cp -a dist/. dist-live/; echo web_build_ok",
            timeout=3600,
        )
        lines.append(build_out[-4000:])

        index_ok = run(c, f"test -f {BASE}/web/dist-live/index.html && echo index_ok", timeout=30).strip()
        chunk = run(
            c,
            f"grep -rl unit-click-gallery {BASE}/web/dist-live/assets/*.js 2>/dev/null | head -1",
            timeout=60,
        ).strip()
        lines.append(f"index={index_ok}")
        lines.append(f"detail_chunk={chunk or '(grep miss)'}")

        text = "\n".join(lines)
        OUT.write_text(text, encoding="utf-8")
        print(text)
        ok = "web_build_ok" in build_out and index_ok == "index_ok"
        return 0 if ok else 1
    finally:
        c.close()


if __name__ == "__main__":
    raise SystemExit(main())