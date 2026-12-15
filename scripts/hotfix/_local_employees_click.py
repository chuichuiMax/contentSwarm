#!/usr/bin/env python3
"""Log in on the public test site and see what the employees page does when clicked."""
from __future__ import annotations

import json
import os
import textwrap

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
        row = await conn.fetchrow("select id, role from users where role in ('admin','superadmin') order by id asc limit 1")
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
    errors, logs, failed = [], [], []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.on("console", lambda msg: logs.append(f"{msg.type}: {msg.text[:300]}") if msg.type in ("error", "warning") else None)
        page.on("pageerror", lambda err: errors.append(str(err)[:800]))
        page.on("requestfailed", lambda req: failed.append(f"{req.url[:160]} {req.failure}"))
        page.goto(f"{BASE}/login", wait_until="domcontentloaded", timeout=60000)
        page.evaluate("(value) => localStorage.setItem('user_token', value)", access)
        page.goto(f"{BASE}/model-manage/employees", wait_until="networkidle", timeout=90000)
        page.wait_for_timeout(2000)
        before = page.evaluate(
            """() => ({
              href: location.href,
              text: (document.body.innerText || '').slice(0, 1200),
              buttons: [...document.querySelectorAll('button,.ant-btn')].map(b => (b.innerText || '').trim()).filter(Boolean).slice(0, 40)
            })"""
        )
        result = {"before": before}
        add = page.get_by_role("button", name="新增员工")
        result["add_count"] = add.count()
        if add.count():
            add.first.click(timeout=8000)
            page.wait_for_timeout(1200)
            result["after_add"] = {
                "modal": page.locator(".ant-modal").count(),
                "has_form": "员工编码" in (page.locator("body").inner_text() or ""),
                "href": page.url,
            }
            page.keyboard.press("Escape")
            page.wait_for_timeout(300)
        edit = page.get_by_role("button", name="编辑").first
        if edit.count():
            edit.click(timeout=8000)
            page.wait_for_timeout(1000)
            result["after_edit"] = {
                "modal": page.locator(".ant-modal:visible").count(),
                "title": page.locator(".ant-modal-title").inner_text() if page.locator(".ant-modal-title").count() else "",
            }
            page.keyboard.press("Escape")
        for start in ("/agent", "/admin-platform/buildings"):
            page.goto(f"{BASE}{start}", wait_until="networkidle", timeout=90000)
            page.get_by_text("账号管理", exact=True).first.wait_for(timeout=20000)
            link = page.locator('a[href="/model-manage/employees"]')
            info = page.evaluate(
                """() => {
                  const link = document.querySelector('a[href="/model-manage/employees"]')
                  const navHrefs = [...document.querySelectorAll('.nav a')].map(a => a.getAttribute('href'))
                  if (!link) return { found: false, href: location.href, navHrefs }
                  const rect = link.getBoundingClientRect()
                  const x = Math.min(window.innerWidth - 2, Math.max(0, rect.left + rect.width / 2))
                  const y = Math.min(window.innerHeight - 2, Math.max(0, rect.top + rect.height / 2))
                  const top = document.elementFromPoint(x, y)
                  return {
                    found: true,
                    href: location.href,
                    rect: { top: rect.top, left: rect.left, width: rect.width, height: rect.height },
                    hit: top ? (top.closest('a')?.getAttribute('href') || top.className || top.tagName) : null,
                    visible: rect.width > 0 && rect.height > 0 && rect.bottom > 0 && rect.top < window.innerHeight
                  }
                }"""
            )
            if link.count():
                link.first.click(timeout=8000)
                page.wait_for_timeout(1500)
            result[f"nav_from_{start}"] = {
                "info": info,
                "href": page.url,
                "shows_add": "新增员工" in (page.locator("body").inner_text() or ""),
            }
        result["errors"] = errors[:12]
        result["console"] = logs[:20]
        result["failed"] = failed[:12]
        out = json.dumps(result, ensure_ascii=False, indent=2)
        from pathlib import Path
        Path(__file__).resolve().with_suffix(".out.txt").write_text(out, encoding="utf-8")
        print(out.encode("ascii", "replace").decode())
        browser.close()


if __name__ == "__main__":
    main()
