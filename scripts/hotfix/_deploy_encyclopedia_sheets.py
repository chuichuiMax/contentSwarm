#!/usr/bin/env python3
"""Deploy title sheets and attach them to the materials encyclopedia file."""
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
]
BACKFILL = textwrap.dedent(
    """
    import asyncio, json, os
    import asyncpg
    from yuxi.services.encyclopedia_recognize_service import split_pdf_by_title
    from yuxi.storage.minio.client import get_minio_client

    async def main():
        data = open("/tmp/material.pdf", "rb").read()
        rendered = split_pdf_by_title(data)
        client = get_minio_client()
        url = (os.environ.get("POSTGRES_URL") or "").replace("postgresql+asyncpg://", "postgresql://")
        conn = await asyncpg.connect(url)
        file_id = await conn.fetchval(
            "select id from encyclopedia_files where source_name like '%材料介绍%' order by created_at limit 1"
        )
        stored = []
        for index, sheet in enumerate(rendered, start=1):
            object_name = f"encyclopedia/{file_id}/{index}.png"
            await client.aupload_file("public", object_name, sheet["data"], content_type="image/png")
            stored.append({"title": sheet["title"], "url": f"/public/{object_name}", "bytes": len(sheet["data"])})
            print(sheet["title"], len(sheet["data"]))
        outline = await conn.fetchval("select outline from encyclopedia_files where id=$1", file_id)
        if isinstance(outline, str):
            outline = json.loads(outline)
        outline["sheets"] = [{"title": item["title"], "url": item["url"]} for item in stored]
        await conn.execute(
            "update encyclopedia_files set outline=$1::json where id=$2",
            json.dumps(outline, ensure_ascii=False),
            file_id,
        )
        await conn.close()
        print("UPDATED")

    asyncio.run(main())
    """
)
TOKEN = textwrap.dedent(
    """
    import asyncio, os
    import asyncpg
    from yuxi.utils.auth_utils import AuthUtils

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
    "test_split_pdf_by_title_crops_each_red_heading, "
    "test_normalize_outline_keeps_brand_and_product; "
    "test_split_pdf_by_title_crops_each_red_heading(); "
    "test_normalize_outline_keeps_brand_and_product(); "
    "print('UNIT_OK')"
)


def ssh(cmd, timeout=90):
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(HOST, username="root", password=PASSWORD, timeout=20)
    try:
        _, stdout, stderr = client.exec_command(cmd, timeout=timeout)
        return stdout.read().decode("utf-8", "replace"), stderr.read().decode("utf-8", "replace")
    finally:
        client.close()


def main() -> int:
    os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(Path.home() / "AppData/Local/ms-playwright")
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(HOST, username="root", password=PASSWORD, timeout=20)
    sftp = client.open_sftp()
    for rel in FILES:
        remote = f"/srv/contentswarm/{rel}"
        sftp.put(str(REPO / rel), remote)
        if rel.startswith("backend/"):
            ssh(f"docker cp '{remote}' api-dev:{'/app/' + rel[len('backend/'):]}")
    with sftp.file("/tmp/_encyclopedia_sheets.py", "w") as handle:
        handle.write(BACKFILL)
    with sftp.file("/tmp/_mint_admin_token.py", "w") as handle:
        handle.write(TOKEN)
    sftp.close()
    client.close()
    unit_out, unit_err = ssh(f'docker exec -w /app api-dev python -c "{UNIT}"')
    sheet_out, sheet_err = ssh(
        "docker cp /tmp/_encyclopedia_sheets.py api-dev:/tmp/_encyclopedia_sheets.py && "
        "docker exec -w /app api-dev python /tmp/_encyclopedia_sheets.py",
        timeout=120,
    )
    ssh("cd /srv/contentswarm && docker compose --env-file .env restart api")
    health = ""
    for _ in range(25):
        health, _err = ssh("curl -sS -m 5 -o /dev/null -w '%{http_code}' http://127.0.0.1:5050/api/system/health || true")
        health = health.strip()
        if health == "200":
            break
        time.sleep(2)
    token_out, token_err = ssh(
        "docker cp /tmp/_mint_admin_token.py api-dev:/tmp/_mint_admin_token.py && "
        "docker exec -w /app api-dev python /tmp/_mint_admin_token.py"
    )
    token = [line.strip() for line in token_out.splitlines() if line.strip().count(".") == 2]
    if not token:
        raise RuntimeError((token_err or token_out or unit_err or sheet_err)[-500:])
    errors = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.on("pageerror", lambda error: errors.append(str(error)[:500]))
        page.goto(f"{BASE}/login", wait_until="domcontentloaded", timeout=60000)
        page.evaluate("(value) => localStorage.setItem('user_token', value)", token[-1])
        page.goto(f"{BASE}/admin-platform/encyclopedia", wait_until="networkidle", timeout=90000)
        page.wait_for_timeout(1000)
        page.locator(".file-card").first.click()
        page.locator(".sheet-tab", has_text="涂裱工材料").wait_for(timeout=15000)
        page.locator(".sheet-image").wait_for(timeout=15000)
        first = page.evaluate(
            """() => {
              const image = document.querySelector('.sheet-image')
              return {
                tabs: [...document.querySelectorAll('.sheet-tab')].map((node) => node.innerText.trim()),
                width: image.naturalWidth,
                jiaguji: document.body.innerText.includes('加固剂')
              }
            }"""
        )
        page.locator(".sheet-tab", has_text="水电、防水材料").click()
        page.wait_for_timeout(400)
        second = page.evaluate(
            """() => {
              const image = document.querySelector('.sheet-image')
              return {
                width: image.naturalWidth,
                src: image.getAttribute('src'),
                shuxin: document.body.innerText.includes('舒芯'),
                jiaguji: document.body.innerText.includes('加固剂')
              }
            }"""
        )
        browser.close()
    result = {
        "unit": "UNIT_OK" in unit_out,
        "unit_err": (unit_err or unit_out)[-500:] if "UNIT_OK" not in unit_out else "",
        "sheets": [line for line in sheet_out.splitlines() if line.strip()],
        "sheet_err": (sheet_err or "")[-400:],
        "health": health,
        "first": first,
        "second": {key: value for key, value in second.items() if key != "src"},
        "src": second.get("src", ""),
        "errors": errors,
    }
    print(json.dumps(result, ensure_ascii=True))
    ok = (
        result["unit"]
        and result["health"] == "200"
        and "涂裱工材料" in first["tabs"]
        and "水电、防水材料" in first["tabs"]
        and first["width"] > 100
        and first["jiaguji"]
        and second["shuxin"]
        and not second["jiaguji"]
        and second["width"] > 100
        and not errors
    )
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
