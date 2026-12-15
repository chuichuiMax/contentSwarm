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
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1366, "height": 768})
        page.goto(f"{BASE}/login", wait_until="domcontentloaded", timeout=60000)
        page.evaluate("(value) => localStorage.setItem('user_token', value)", access)
        page.goto(f"{BASE}/model-manage/employees", wait_until="networkidle", timeout=90000)
        page.wait_for_timeout(1000)
        data = page.evaluate(
            """() => {
              const cells = [...document.querySelectorAll('.ant-table-tbody td')].filter(td => (td.innerText || '').includes('徐铁锤子') || (td.innerText || '').includes('H04454'))
              const describe = (el) => {
                const r = el.getBoundingClientRect()
                const s = getComputedStyle(el)
                return { text: (el.innerText || '').slice(0, 20), top: r.top, left: r.left, w: r.width, h: r.height, display: s.display, visibility: s.visibility, opacity: s.opacity }
              }
              const scrollers = [...document.querySelectorAll('.ant-table-content, .ant-table-body, .ant-table-wrapper')].map(el => {
                const s = getComputedStyle(el)
                const r = el.getBoundingClientRect()
                return { cls: el.className, client: el.clientWidth, scroll: el.scrollWidth, overflowX: s.overflowX, top: r.top, h: r.height }
              })
              const headers = [...document.querySelectorAll('.ant-table-thead th')].map(th => (th.innerText || '').replace(/\\s+/g, ' ').trim())
              return { cells: cells.map(describe), scrollers, headers }
            }"""
        )
        Path(__file__).resolve().with_suffix(".out.txt").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        browser.close()


if __name__ == "__main__":
    main()
