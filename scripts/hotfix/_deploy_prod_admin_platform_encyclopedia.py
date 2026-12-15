#!/usr/bin/env python3
"""Deploy 楼盘管理 / 鸿扬百科 / 户型图库分享 + 小程序同源 API 到生产 (172.16.103.17).

- 后端：/opt/contentSwarm → api-dev 挂载，restart 后生效
- 前端：pnpm build → web/dist-live（Nginx 静态）
- 小程序：依赖本机已发布的 ai-acquireCustomers 包；此处仅同步 ContentSwarm 后端

用法::

  set DEPLOY_SSH_PASSWORD=...   # 或 .deploy/10317.password
  python scripts/hotfix/_deploy_prod_admin_platform_encyclopedia.py
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path, PurePosixPath

import paramiko

REPO = Path(__file__).resolve().parents[2]
HOST = "172.16.103.17"
BASE = "/opt/contentSwarm"
PUBLIC_BASE = os.environ.get("DEPLOY_PUBLIC_BASE", "https://ai.hi-run.net").rstrip("/")
INIT_PATCH = REPO / "scripts" / "hotfix" / "_prod_init_patch.py"
OUT = Path(__file__).resolve().with_suffix(".out.txt")

BACKEND_FILES = (
    "backend/package/yuxi/repositories/encyclopedia_file_repository.py",
    "backend/package/yuxi/repositories/estate_building_repository.py",
    "backend/package/yuxi/services/admin_platform_bundle_service.py",
    "backend/package/yuxi/services/encyclopedia_recognize_service.py",
    "backend/package/yuxi/services/estate_building_service.py",
    "backend/package/yuxi/services/estate_building_link_tab.py",
    "backend/package/yuxi/services/estate_project_service.py",
    "backend/package/yuxi/services/hi_run_designer_service.py",
    "backend/package/yuxi/storage/postgres/models_content.py",
    "backend/server/routers/encyclopedia_router.py",
    "backend/server/routers/estate_building_router.py",
    "backend/server/routers/mp_router.py",
    "backend/server/main.py",
    "backend/test/unit/content/test_encyclopedia_recognize.py",
)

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

VERIFY_PY = r"""
import asyncio
import json
from yuxi.services.admin_platform_bundle_service import ensure_admin_platform_bundle_table, get_admin_platform_bundle
from yuxi.services.encyclopedia_recognize_service import prepare_share_outline, _public_path_from_media_url
from yuxi.storage.postgres.manager import pg_manager


async def main():
    assert _public_path_from_media_url("https://x/public/a.jpg") == "/public/a.jpg"
    o = prepare_share_outline(
        "t",
        [],
        sheet_groups=[{"label": "效果图", "sheets": [{"title": "客厅", "url": "/public/images/u/x.jpg"}]}],
        unit_gallery={"building_name": "测", "folder_name": "1栋", "area": "100㎡"},
    )
    assert o.get("share_kind") == "unit_gallery"
    pg_manager.initialize()
    async with pg_manager.get_async_session_context() as db:
        await ensure_admin_platform_bundle_table(db)
        bundle = await get_admin_platform_bundle(db)
    print(json.dumps({"share_kind": o.get("share_kind"), "bundle_keys": len(bundle.get("bundle") or {})}))


asyncio.run(main())
"""


def _pw() -> str:
    direct = os.environ.get("DEPLOY_SSH_PASSWORD", "").strip()
    if direct:
        return direct
    for p in (
        REPO / ".deploy" / "10317.password",
        REPO / ".deploy" / "prod.password",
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


def http_code(url: str) -> int:
    try:
        req = urllib.request.Request(url, method="GET")
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.status
    except urllib.error.HTTPError as exc:
        return exc.code


def main() -> int:
    pw = _pw()

    all_files = (*BACKEND_FILES, *WEB_FILES)
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=pw, timeout=30)
    lines: list[str] = []
    try:
        sftp = c.open_sftp()
        for rel in all_files:
            src = REPO / rel
            if not src.is_file():
                raise FileNotFoundError(src)
            remote = f"{BASE}/{PurePosixPath(rel)}"
            run(c, f"mkdir -p '{PurePosixPath(remote).parent}'", timeout=60)
            sftp.put(str(src), remote)
            lines.append(f"PUT {rel}")
        if INIT_PATCH.is_file():
            sftp.put(str(INIT_PATCH), "/tmp/_prod_init_patch.py")
        with sftp.file("/tmp/_verify_prod_admin_enc.py", "w") as handle:
            handle.write(VERIFY_PY.strip() + "\n")
        sftp.close()

        if INIT_PATCH.is_file():
            lines.append(run(c, "python3 /tmp/_prod_init_patch.py", timeout=60))

        lines.append(">>> web build")
        web_build = run(
            c,
            f"set -e; cd {BASE}/web; docker run --rm -v {BASE}/web:/web -w /web node:22-alpine "
            "sh -c 'corepack enable && pnpm run build'; "
            "rm -rf dist-live.bak; cp -a dist-live dist-live.bak 2>/dev/null || true; "
            "mkdir -p dist-live; rm -rf dist-live/*; cp -a dist/. dist-live/; echo web_build_ok",
            timeout=3600,
        )
        lines.append(web_build[-2000:])

        lines.append(">>> restart api")
        lines.append(run(c, "docker restart api-dev", timeout=120))
        time.sleep(15)

        health_ok = False
        for i in range(25):
            code = run(
                c,
                "curl -sS -m 8 -o /dev/null -w '%{http_code}' http://127.0.0.1:5050/api/system/health || true",
                timeout=20,
            ).strip()
            lines.append(f"health[{i}]={code}")
            if code == "200":
                health_ok = True
                break
            time.sleep(2)

        lines.append(
            run(
                c,
                "docker cp /tmp/_verify_prod_admin_enc.py api-dev:/tmp/_verify_prod_admin_enc.py && "
                "docker exec -w /app -e PYTHONPATH=/app/package api-dev python /tmp/_verify_prod_admin_enc.py",
                timeout=120,
            )
        )

        openapi_raw = run(
            c,
            "docker exec api-dev python -c \"import urllib.request; "
            "print(urllib.request.urlopen('http://127.0.0.1:5050/openapi.json', timeout=15).read().decode())\"",
            timeout=60,
        )
        spec = json.loads(openapi_raw)
        paths = spec.get("paths", {})
        need = [
            "/api/mp/admin-platform/bundle",
            "/api/mp/encyclopedia/shares",
            "/api/mp/encyclopedia/files",
            "/api/estate-buildings/admin-platform/bundle",
            "/api/encyclopedia/shares",
        ]
        openapi_hits = {p: p in paths for p in need}
        lines.append("openapi " + json.dumps(openapi_hits, ensure_ascii=False))

        share_spa = http_code(f"{PUBLIC_BASE}/share/encyclopedia/demo-share-id")
        lines.append(f"public_share_spa_http={share_spa}")

        text = "\n".join(lines)
        OUT.write_text(text, encoding="utf-8")
        print(text)

        ok_openapi = all(openapi_hits.values())
        return 0 if health_ok and ok_openapi and "web_build_ok" in web_build else 1
    finally:
        c.close()


if __name__ == "__main__":
    raise SystemExit(main())