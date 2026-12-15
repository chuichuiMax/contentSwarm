#!/usr/bin/env python3
"""Open encyclopedia and click the first file card."""
from __future__ import annotations

import json
import os
import textwrap
from pathlib import Path

import paramiko
from playwright.sync_api import sync_playwright

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
BASE = "http://124.232.148.28:8080"
OUT = Path(__file__).resolve().with_suffix(".out.txt")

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


def token() -> str:
    local = Path(__file__).resolve().parents[2] / "web/src/views/admin/EncyclopediaOutlineView.vue"
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=PASSWORD, timeout=20)
    try:
        sftp = c.open_sftp()
        sftp.put(str(local), "/srv/contentswarm/web/src/views/admin/EncyclopediaOutlineView.vue")
        with sftp.file("/tmp/_mint_admin_token.py", "w") as handle:
            handle.write(TOKEN_SCRIPT)
        sftp.close()
        _, stdout, stderr = c.exec_command(
            "docker cp /tmp/_mint_admin_token.py api-dev:/tmp/_mint_admin_token.py && docker exec -w /app api-dev python /tmp/_mint_admin_token.py",
            timeout=40,
        )
        out = stdout.read().decode("utf-8", "replace")
        err = stderr.read().decode("utf-8", "replace")
    finally:
        c.close()
    line = [item.strip() for item in out.splitlines() if item.strip().count(".") == 2]
    if not line:
        raise RuntimeError((err or out)[-800:])
    return line[-1]


def main() -> None:
    access = token()
    errors, logs = [], []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.on("pageerror", lambda err: errors.append(str(err)[:1000]))
        page.on("console", lambda msg: logs.append(f"{msg.type}: {msg.text[:400]}") if msg.type == "error" else None)
        page.goto(f"{BASE}/login", wait_until="domcontentloaded", timeout=60000)
        page.evaluate("(value) => localStorage.setItem('user_token', value)", access)
        page.goto(f"{BASE}/admin-platform/encyclopedia", wait_until="networkidle", timeout=90000)
        page.wait_for_timeout(1500)
        cards = page.locator(".file-card")
        names = cards.locator(".file-name").all_inner_texts()
        result = {"cards": names[:12], "count": cards.count()}
        if cards.count():
            cards.first.click()
            page.wait_for_timeout(800)
            page.locator(".part-head .item-box").nth(3).click()
            page.wait_for_timeout(400)
            result["select_all"] = page.evaluate("""() => {
              const card = document.querySelectorAll('.part-card')[3]
              const boxes = [...card.querySelectorAll('.item-row .item-box')]
              const head = card.querySelector('.part-head .item-box')
              return {
                headOn: head.classList.contains('on'),
                items: boxes.length,
                checked: boxes.filter((box) => box.classList.contains('on')).length
              }
            }""")
            result["after"] = {
                "href": page.url,
                "text": (page.locator("body").inner_text() or "")[:1500],
                "html_len": len(page.locator("#app-router-view").inner_html() if page.locator("#app-router-view").count() else ""),
            }
            page.screenshot(path=str(Path(__file__).resolve().parent / "_encyclopedia_click.png"))
        result["errors"] = errors
        result["console"] = logs[:20]
        OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        browser.close()


if __name__ == "__main__":
    main()
