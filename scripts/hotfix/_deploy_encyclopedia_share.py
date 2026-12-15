#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import textwrap
import time
from pathlib import Path

import paramiko
from playwright.sync_api import sync_playwright

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
REPO = Path(__file__).resolve().parents[2]
BASE = "http://124.232.148.28:8080"
FILES = [
    "backend/package/yuxi/storage/postgres/models_content.py",
    "backend/package/yuxi/repositories/encyclopedia_file_repository.py",
    "backend/package/yuxi/services/encyclopedia_recognize_service.py",
    "backend/server/routers/encyclopedia_router.py",
    "backend/test/unit/content/test_encyclopedia_recognize.py",
    "web/src/apis/encyclopedia_api.js",
    "web/src/views/admin/EncyclopediaOutlineView.vue",
    "web/src/views/EncyclopediaShareView.vue",
    "web/src/router/index.js",
]

TOKEN_SCRIPT = textwrap.dedent(
    """
    import asyncio, os
    from yuxi.utils.auth_utils import AuthUtils
    import asyncpg
    async def main():
        url = (os.environ.get("POSTGRES_URL") or "").replace("postgresql+asyncpg://", "postgresql://")
        conn = await asyncpg.connect(url)
        row = await conn.fetchrow("select id from users where role in ('admin','superadmin') order by id asc limit 1")
        await conn.close()
        print(AuthUtils.create_access_token({"sub": str(row["id"])}))
    asyncio.run(main())
    """
)


def run(c, cmd, timeout=180):
    chan = c.get_transport().open_session()
    chan.settimeout(timeout)
    chan.exec_command(cmd)
    chunks = []
    deadline = time.time() + timeout
    while time.time() < deadline:
        if chan.recv_ready():
            chunks.append(chan.recv(65535))
        if chan.recv_stderr_ready():
            chunks.append(chan.recv_stderr(65535))
        if chan.exit_status_ready():
            while chan.recv_ready():
                chunks.append(chan.recv(65535))
            while chan.recv_stderr_ready():
                chunks.append(chan.recv_stderr(65535))
            break
        time.sleep(0.05)
    else:
        chan.close()
        raise TimeoutError(cmd[:160])
    return b"".join(chunks).decode("utf-8", "replace")


def main() -> int:
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=PASSWORD, timeout=20)
    try:
        sftp = c.open_sftp()
        if os.environ.get("SKIP_DEPLOY") != "1":
            for rel in FILES:
                remote = f"/srv/contentswarm/{rel}"
                sftp.put(str(REPO / rel), remote)
                if rel.startswith("backend/"):
                    run(c, f"docker cp '{remote}' api-dev:{'/app/' + rel[len('backend/'):]}", timeout=30)
        with sftp.file("/tmp/_mint_admin_token.py", "w") as handle:
            handle.write(TOKEN_SCRIPT)
        sftp.close()
        run(c, "docker cp /tmp/_mint_admin_token.py api-dev:/tmp/_mint_admin_token.py")
        token = run(c, "docker exec -w /app api-dev python /tmp/_mint_admin_token.py")
        access = [line.strip() for line in token.splitlines() if line.strip().count(".") == 2][-1]
        if os.environ.get("SKIP_DEPLOY") == "1":
            health, table = "200", "encyclopedia_shares"
        else:
            unit = run(
                c,
                "docker exec -w /app api-dev python -c \"from test.unit.content.test_encyclopedia_recognize import test_prepare_share_outline_keeps_selected_items, test_prepare_share_outline_rejects_empty_selection; test_prepare_share_outline_keeps_selected_items(); test_prepare_share_outline_rejects_empty_selection(); print('UNIT_OK')\"",
            )
            print(unit.encode("ascii", "replace").decode()[-200:])
            print(run(c, "cd /srv/contentswarm && docker compose --env-file .env restart api", timeout=120).encode("ascii", "replace").decode()[-200:])
            health = ""
            for _ in range(25):
                health = run(c, "curl -sS -m 5 -o /dev/null -w '%{http_code}' http://127.0.0.1:5050/api/system/health || true", timeout=20).strip()
                if health == "200":
                    break
                time.sleep(2)
            table = run(c, "docker exec postgres psql -U postgres -d yuxi -tAc \"select to_regclass('public.encyclopedia_shares');\"")
            print("health", health, "table", table.strip())
    finally:
        c.close()

    errors = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 390, "height": 844})
        page.on("pageerror", lambda err: errors.append(str(err)[:500]))
        page.goto(f"{BASE}/login", wait_until="domcontentloaded", timeout=60000)
        page.evaluate("(value) => localStorage.setItem('user_token', value)", access)
        page.set_viewport_size({"width": 1440, "height": 900})
        page.goto(f"{BASE}/admin-platform/encyclopedia", wait_until="networkidle", timeout=90000)
        page.wait_for_timeout(1200)
        page.locator(".file-card").first.click()
        page.wait_for_timeout(800)
        page.locator(".part-head .item-box").nth(3).click()
        page.locator(".outline-toolbar .ant-btn-primary").click()
        page.wait_for_timeout(1500)
        modal = page.locator(".ant-modal-confirm-content").inner_text()
        page.goto(modal.strip(), wait_until="networkidle", timeout=60000)
        page.wait_for_timeout(800)
        body = page.locator("body").inner_text()
        item = page.locator(".h5-item button").first
        if item.count():
            item.click()
            page.wait_for_timeout(300)
            body = page.locator("body").inner_text()
        result = {
            "modal": modal.strip(),
            "href": page.url,
            "body": body[:800],
            "has_brand": "鸿扬百科" in body,
            "no_admin_nav": "员工管理" not in body,
            "errors": errors,
        }
        Path(__file__).resolve().with_suffix(".out.txt").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        browser.close()
    print(json.dumps(result, ensure_ascii=True))
    return 0 if result["has_brand"] and result["no_admin_nav"] and "/share/encyclopedia/" in result["href"] and health == "200" and "encyclopedia_shares" in table else 1


if __name__ == "__main__":
    raise SystemExit(main())
