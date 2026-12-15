#!/usr/bin/env python3
"""Deploy the three-level encyclopedia outline and check the detail page."""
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
BASE = "http://124.232.148.28:8080"
REPO = Path(__file__).resolve().parents[2]
FILES = [
    "backend/package/yuxi/services/encyclopedia_recognize_service.py",
    "backend/test/unit/content/test_encyclopedia_recognize.py",
    "web/src/views/admin/EncyclopediaOutlineView.vue",
    "web/src/views/EncyclopediaShareView.vue",
    "scripts/hotfix/_regroup_encyclopedia_outline.py",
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
UNIT = (
    "from test.unit.content.test_encyclopedia_recognize import "
    "test_normalize_outline_keeps_brand_and_product, "
    "test_prepare_share_outline_keeps_brand_group, "
    "test_render_share_page_shows_brand_and_product, "
    "test_render_share_page_shows_content_and_escapes_html, "
    "test_prepare_share_outline_keeps_selected_items, "
    "test_normalize_outline_keeps_parts_and_drops_empty_items; "
    "test_normalize_outline_keeps_brand_and_product(); "
    "test_prepare_share_outline_keeps_brand_group(); "
    "test_render_share_page_shows_brand_and_product(); "
    "test_render_share_page_shows_content_and_escapes_html(); "
    "test_prepare_share_outline_keeps_selected_items(); "
    "test_normalize_outline_keeps_parts_and_drops_empty_items(); "
    "print('UNIT_OK')"
)


def ssh(cmd, timeout=60):
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(HOST, username="root", password=PASSWORD, timeout=20)
    try:
        _, stdout, stderr = client.exec_command(cmd, timeout=timeout)
        out = stdout.read().decode("utf-8", "replace")
        err = stderr.read().decode("utf-8", "replace")
    finally:
        client.close()
    return out, err


def main() -> int:
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(HOST, username="root", password=PASSWORD, timeout=20)
    sftp = client.open_sftp()
    for rel in FILES:
        remote = f"/srv/contentswarm/{rel}"
        sftp.put(str(REPO / rel), remote)
        if rel.startswith("backend/"):
            ssh(f"docker cp '{remote}' api-dev:{'/app/' + rel[len('backend/'):]}")
    with sftp.file("/tmp/_mint_admin_token.py", "w") as handle:
        handle.write(TOKEN_SCRIPT)
    sftp.close()
    client.close()
    ssh("docker cp /srv/contentswarm/scripts/hotfix/_regroup_encyclopedia_outline.py api-dev:/tmp/_regroup_encyclopedia_outline.py")
    unit_out, unit_err = ssh(f'docker exec -w /app api-dev python -c "{UNIT}"')
    tree_out, tree_err = ssh("docker exec -w /app api-dev python /tmp/_regroup_encyclopedia_outline.py")
    ssh("cd /srv/contentswarm && docker compose --env-file .env restart api")
    health = ""
    for _ in range(25):
        health, _err = ssh("curl -sS -m 5 -o /dev/null -w '%{http_code}' http://127.0.0.1:5050/api/system/health || true")
        health = health.strip()
        if health == "200":
            break
        time.sleep(2)
    token_out, token_err = ssh(
        "docker cp /tmp/_mint_admin_token.py api-dev:/tmp/_mint_admin_token.py && docker exec -w /app api-dev python /tmp/_mint_admin_token.py"
    )
    token = [line.strip() for line in token_out.splitlines() if line.strip().count(".") == 2]
    if not token:
        raise RuntimeError((token_err or token_out)[-400:])
    errors, logs = [], []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.on("pageerror", lambda err: errors.append(str(err)[:800]))
        page.on("console", lambda msg: logs.append(msg.text[:300]) if msg.type == "error" else None)
        page.goto(f"{BASE}/login", wait_until="domcontentloaded", timeout=60000)
        page.evaluate("(value) => localStorage.setItem('user_token', value)", token[-1])
        page.goto(f"{BASE}/admin-platform/encyclopedia", wait_until="networkidle", timeout=90000)
        page.wait_for_timeout(1200)
        page.locator(".file-card").first.click()
        page.wait_for_timeout(1000)
        page.locator(".group-title", has_text="瑞士西卡").wait_for(timeout=15000)
        before = page.evaluate(
            """() => {
              const brand = [...document.querySelectorAll('.group-head')].find((row) => row.innerText.includes('瑞士西卡'))
              const product = [...document.querySelectorAll('.item-title')].find((row) => row.innerText.trim() === '加固剂')
              return {
                brands: [...document.querySelectorAll('.group-title')].map((node) => node.innerText.trim()),
                product: Boolean(product),
                productChecked: product?.closest('.item-row')?.querySelector('.item-box')?.classList.contains('on') || false,
                brandChecked: brand?.querySelector('.item-box')?.classList.contains('on') || false
              }
            }"""
        )
        page.locator(".group-head", has_text="瑞士西卡").locator(".item-box").click()
        page.wait_for_timeout(300)
        after = page.evaluate(
            """() => {
              const rows = [...document.querySelectorAll('.item-row')]
              const picked = rows.filter((row) => row.querySelector('.item-box.on')).map((row) => row.querySelector('.item-title').innerText.trim())
              const brand = [...document.querySelectorAll('.group-head')].find((row) => row.innerText.includes('瑞士西卡'))
              return {
                brandOn: brand?.querySelector('.item-box')?.classList.contains('on') || false,
                picked
              }
            }"""
        )
        page.locator(".item-row", has_text="加固剂").locator(".item-box").click()
        page.wait_for_timeout(200)
        partial = page.evaluate(
            """() => {
              const brand = [...document.querySelectorAll('.group-head')].find((row) => row.innerText.includes('瑞士西卡'))
              const box = brand?.querySelector('.item-box')
              return { partial: box?.classList.contains('partial') || false, on: box?.classList.contains('on') || false }
            }"""
        )
        browser.close()
    result = {
        "unit": "UNIT_OK" in unit_out,
        "unit_err": (unit_err or unit_out)[-400:] if "UNIT_OK" not in unit_out else "",
        "health": health,
        "tree": [line for line in tree_out.splitlines() if line.strip()][:24],
        "tree_err": (tree_err or "")[-300:],
        "before": before,
        "after_brand_count": len(after["picked"]),
        "after_has_agent": "加固剂" in after["picked"],
        "brand_on": after["brandOn"],
        "partial": partial,
        "errors": errors[:4],
        "logs": logs[:4],
    }
    print(json.dumps(result, ensure_ascii=True))
    ok = result["unit"] and result["health"] == "200" and result["before"]["product"] and result["brand_on"] and result["after_has_agent"] and result["partial"]["partial"] and not errors
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
