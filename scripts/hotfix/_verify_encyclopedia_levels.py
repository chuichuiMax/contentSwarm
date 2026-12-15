#!/usr/bin/env python3
"""Open the encyclopedia detail and check brand/product checkboxes."""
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
    import asyncio, json, os
    import asyncpg
    from yuxi.utils.auth_utils import AuthUtils

    async def main():
        url = (os.environ.get("POSTGRES_URL") or "").replace("postgresql+asyncpg://", "postgresql://")
        conn = await asyncpg.connect(url)
        row = await conn.fetchrow("select id from users where role in ('admin','superadmin') order by id asc limit 1")
        outline = await conn.fetchval("select outline from encyclopedia_files order by created_at limit 1")
        await conn.close()
        if isinstance(outline, str):
            outline = json.loads(outline)
        tree = []
        for part in (outline or {}).get("parts") or []:
            tree.append(part.get("title"))
            for group in part.get("groups") or []:
                tree.append("  " + group.get("title", "") + " | " + "、".join(item.get("title", "") for item in group.get("items") or []))
        print("TREE")
        print("\\n".join(tree))
        print("TOKEN")
        print(AuthUtils.create_access_token({"sub": str(row["id"])}))

    asyncio.run(main())
    """
)


def main() -> int:
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(HOST, username="root", password=PASSWORD, timeout=20)
    sftp = client.open_sftp()
    with sftp.file("/tmp/_mint_admin_token.py", "w") as handle:
        handle.write(TOKEN_SCRIPT)
    sftp.close()
    _, stdout, stderr = client.exec_command(
        "docker cp /tmp/_mint_admin_token.py api-dev:/tmp/_mint_admin_token.py && docker exec -w /app api-dev python /tmp/_mint_admin_token.py",
        timeout=40,
    )
    out = stdout.read().decode("utf-8", "replace")
    err = stderr.read().decode("utf-8", "replace")
    client.close()
    if "TOKEN" not in out:
        raise RuntimeError((err or out)[-500:])
    tree, token_block = out.split("TOKEN", 1)
    token = [line.strip() for line in token_block.splitlines() if line.strip().count(".") == 2][-1]
    errors = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.on("pageerror", lambda error: errors.append(str(error)[:800]))
        page.goto(f"{BASE}/login", wait_until="domcontentloaded", timeout=60000)
        page.evaluate("(value) => localStorage.setItem('user_token', value)", token)
        page.goto(f"{BASE}/admin-platform/encyclopedia", wait_until="networkidle", timeout=90000)
        page.wait_for_timeout(1200)
        page.locator(".file-card").first.click()
        page.locator(".group-title", has_text="瑞士西卡").wait_for(timeout=15000)
        page.locator(".group-head", has_text="瑞士西卡").locator(".item-box").click()
        page.wait_for_timeout(300)
        selected = page.evaluate(
            """() => [...document.querySelectorAll('.item-row')]
              .filter((row) => row.querySelector('.item-box.on'))
              .map((row) => row.querySelector('.item-title').innerText.trim())"""
        )
        page.locator(".item-row", has_text="加固剂").locator(".item-box").click()
        page.wait_for_timeout(200)
        brand = page.evaluate(
            """() => {
              const row = [...document.querySelectorAll('.group-head')].find((item) => item.innerText.includes('瑞士西卡'))
              const box = row.querySelector('.item-box')
              return { on: box.classList.contains('on'), partial: box.classList.contains('partial') }
            }"""
        )
        browser.close()
    result = {
        "tree": [line for line in tree.splitlines() if line.strip() and line.strip() != "TREE"][:20],
        "selected_count": len(selected),
        "has_jiaguji": "加固剂" in selected,
        "brand": brand,
        "errors": errors,
    }
    print(json.dumps(result, ensure_ascii=True))
    return 0 if result["has_jiaguji"] and brand["partial"] and not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
