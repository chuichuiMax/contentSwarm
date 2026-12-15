#!/usr/bin/env python3
"""103.15 测试 + 103.17 生产：设计师/项目经理资质分享（API + Web dist-live）。"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path, PurePosixPath

import paramiko

REPO = Path(__file__).resolve().parents[2]
TEST_HOST = "172.16.103.15"
PROD_HOST = "172.16.103.17"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
OUT = Path(__file__).resolve().with_suffix(".out.txt")

TEST_ROOT = "/srv/contentswarm"
PROD_ROOT = "/opt/contentSwarm"

BACKEND_REL = "backend/server/routers/estate_building_router.py"
BACKEND_CONTAINER = "/app/server/routers/estate_building_router.py"

WEB_FILES = (
    "web/src/apis/estate_building_api.js",
    "web/src/components/admin/ModalTitleShare.vue",
    "web/src/components/admin/DesignerProfileModal.vue",
    "web/src/utils/estateShareLinks.js",
    "web/src/views/DesignerShareView.vue",
    "web/src/views/PmQualificationShareView.vue",
    "web/src/views/EmployeeManageView.vue",
    "web/src/views/admin/BuildingManageView.vue",
    "web/src/router/index.js",
    "web/src/components/shared/ImageTapPreview.vue",
)


def run(c: paramiko.SSHClient, cmd: str, timeout: int = 3600) -> str:
    _, o, e = c.exec_command(cmd, timeout=timeout)
    out = o.read().decode("utf-8", errors="replace")
    err = e.read().decode("utf-8", errors="replace")
    if err.strip():
        out = f"{out}\n[stderr]\n{err}".strip()
    return out


def wait_health(c: paramiko.SSHClient, lines: list[str], label: str) -> bool:
    for i in range(40):
        code = run(
            c,
            "curl -sS -m 6 -o /dev/null -w '%{http_code}' http://127.0.0.1:5050/api/system/health || true",
            timeout=15,
        ).strip()
        lines.append(f"{label} health[{i}]={code}")
        if code == "200":
            return True
        time.sleep(2)
    lines.append(run(c, "docker logs api-dev --tail 30 2>&1", timeout=30))
    return False


def put_files(c: paramiko.SSHClient, root: str, rels: tuple[str, ...], lines: list[str]) -> None:
    sftp = c.open_sftp()
    for rel in rels:
        local = REPO / rel
        if not local.is_file():
            raise FileNotFoundError(local)
        remote = f"{root}/{PurePosixPath(rel)}"
        run(c, f"mkdir -p '{PurePosixPath(remote).parent}'", timeout=60)
        sftp.put(str(local), remote)
        lines.append(f"PUT {rel} -> {root}")
    sftp.close()


def deploy_backend(c: paramiko.SSHClient, root: str, lines: list[str]) -> None:
    local = REPO / BACKEND_REL
    remote = f"{root}/{BACKEND_REL}"
    run(c, f"mkdir -p '{PurePosixPath(remote).parent}'", timeout=30)
    sftp = c.open_sftp()
    sftp.put(str(local), remote)
    sftp.close()
    run(c, f"docker cp '{remote}' api-dev:{BACKEND_CONTAINER}", timeout=45)
    lines.append(f"docker cp {BACKEND_REL}")
    lines.append(run(c, f"cd {root} && docker compose --env-file .env restart api", timeout=120))


def verify_public_routes(c: paramiko.SSHClient, lines: list[str], label: str) -> bool:
    openapi = run(
        c,
        "curl -sS -m 20 http://127.0.0.1:5050/openapi.json | "
        "python3 -c \"import sys,json; d=json.load(sys.stdin); "
        "p=[k for k in d.get('paths',{}) if 'public/designer-info' in k or 'public/pm-qualification' in k]; "
        "print('paths', sorted(p))\"",
        timeout=40,
    ).strip()
    lines.append(f"{label} openapi: {openapi}")
    return "public/designer-info" in openapi and "public/pm-qualification" in openapi


def prod_web_build(c: paramiko.SSHClient, lines: list[str]) -> bool:
    build_out = run(
        c,
        f"set -e; cd {PROD_ROOT}/web; docker run --rm -v {PROD_ROOT}/web:/web -w /web node:22-alpine "
        "sh -c 'corepack enable && pnpm run build 2>&1'; "
        "rm -rf dist-live.bak; cp -a dist-live dist-live.bak 2>/dev/null || true; "
        "mkdir -p dist-live; rm -rf dist-live/*; cp -a dist/. dist-live/; echo web_build_ok",
        timeout=3600,
    )
    lines.append(build_out[-4500:])
    index_ok = run(c, f"test -f {PROD_ROOT}/web/dist-live/index.html && echo index_ok", timeout=30).strip()
    share_js = run(
        c,
        f"grep -rl DesignerShareView {PROD_ROOT}/web/dist-live/assets/*.js 2>/dev/null | head -1",
        timeout=60,
    ).strip()
    lines.append(f"index={index_ok} designer_chunk={share_js or '(miss)'}")
    return "web_build_ok" in build_out and index_ok == "index_ok" and bool(share_js)


def main() -> int:
    lines: list[str] = []
    ok_test = ok_prod = False

    # --- 103.15 test ---
    tc = paramiko.SSHClient()
    tc.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    tc.connect(TEST_HOST, username="root", password=PASSWORD, timeout=30)
    try:
        put_files(tc, TEST_ROOT, WEB_FILES, lines)
        deploy_backend(tc, TEST_ROOT, lines)
        ok_test = wait_health(tc, lines, "TEST") and verify_public_routes(tc, lines, "TEST")
        modal = run(
            tc,
            f"test -f {TEST_ROOT}/web/src/components/admin/ModalTitleShare.vue && echo modal_ok",
            timeout=20,
        ).strip()
        vite = run(
            tc,
            "curl -sS -m 10 -o /dev/null -w '%{http_code}' http://127.0.0.1:5173/ || echo down",
            timeout=20,
        ).strip()
        lines.append(f"TEST modal={modal} vite={vite}")
        ok_test = ok_test and modal == "modal_ok" and vite in {"200", "304"}
    finally:
        tc.close()

    # --- 103.17 prod ---
    pc = paramiko.SSHClient()
    pc.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    pc.connect(PROD_HOST, username="root", password=PASSWORD, timeout=30)
    try:
        put_files(pc, PROD_ROOT, WEB_FILES, lines)
        deploy_backend(pc, PROD_ROOT, lines)
        ok_api = wait_health(pc, lines, "PROD") and verify_public_routes(pc, lines, "PROD")
        ok_web = prod_web_build(pc, lines)
        ok_prod = ok_api and ok_web
    finally:
        pc.close()

    text = "\n".join(lines)
    OUT.write_text(text, encoding="utf-8")
    print(text)
    return 0 if ok_test and ok_prod else 1


if __name__ == "__main__":
    raise SystemExit(main())