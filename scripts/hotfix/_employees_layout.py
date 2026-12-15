#!/usr/bin/env python3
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
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=PASSWORD, timeout=20)
    try:
        sftp = c.open_sftp()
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
    shots = Path(__file__).resolve().parent
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1366, "height": 768})
        page.goto(f"{BASE}/login", wait_until="domcontentloaded", timeout=60000)
        page.evaluate("(value) => localStorage.setItem('user_token', value)", access)
        page.goto(f"{BASE}/model-manage/employees", wait_until="networkidle", timeout=90000)
        page.wait_for_timeout(1500)
        metrics = page.evaluate(
            """() => {
              const edit = [...document.querySelectorAll('button')].find(b => (b.innerText || '').includes('编辑'))
              const row = document.querySelector('.ant-table-tbody tr')
              const box = (el) => {
                if (!el) return null
                const r = el.getBoundingClientRect()
                return { top: r.top, left: r.left, right: r.right, bottom: r.bottom, width: r.width }
              }
              const table = document.querySelector('.ant-table-content') || document.querySelector('.ant-table-body')
              return {
                viewport: { w: innerWidth, h: innerHeight },
                edit: box(edit),
                row: box(row),
                tableScroll: table ? { client: table.clientWidth, scroll: table.scrollWidth } : null,
                switchDisabled: !!document.querySelector('.ant-switch-disabled')
              }
            }"""
        )
        page.screenshot(path=str(shots / "_employees_page.png"), full_page=False)
        # click first data row, not a button
        page.locator(".ant-table-tbody tr").first.locator("td").nth(2).click(timeout=5000)
        page.wait_for_timeout(600)
        metrics["after_row_click_modal"] = page.locator(".ant-modal:visible").count()
        metrics["after_row_href"] = page.url
        zero = page.get_by_role("button", name="0", exact=True).first
        if zero.count():
            zero.click(timeout=5000)
            page.wait_for_timeout(1500)
            metrics["after_zero"] = {"href": page.url, "text": (page.locator("body").inner_text() or "")[:300]}
        OUT.write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8")
        browser.close()


if __name__ == "__main__":
    main()
