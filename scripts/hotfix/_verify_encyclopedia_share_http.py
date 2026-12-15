#!/usr/bin/env python3
"""Create an encyclopedia share and read it back from the public API."""
from __future__ import annotations

import json
import os
import textwrap
import time
import urllib.request
from pathlib import Path

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
BASE = "http://124.232.148.28:8080"
REPO = Path(__file__).resolve().parents[2]
FILES = [
    "backend/package/yuxi/services/encyclopedia_recognize_service.py",
    "backend/package/yuxi/storage/postgres/models_content.py",
    "backend/server/routers/encyclopedia_router.py",
    "backend/server/main.py",
    "backend/test/unit/content/test_encyclopedia_recognize.py",
    "web/src/views/EncyclopediaShareView.vue",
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


def ssh(cmd, timeout=40):
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=PASSWORD, timeout=20)
    try:
        _, stdout, stderr = c.exec_command(cmd, timeout=timeout)
        out = stdout.read().decode("utf-8", "replace")
        err = stderr.read().decode("utf-8", "replace")
    finally:
        c.close()
    return out, err


def main() -> int:
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=PASSWORD, timeout=20)
    sftp = c.open_sftp()
    for rel in FILES:
        remote = f"/srv/contentswarm/{rel}"
        sftp.put(str(REPO / rel), remote)
        if rel.startswith("backend/"):
            ssh(f"docker cp '{remote}' api-dev:{'/app/' + rel[len('backend/'):]}")
    with sftp.file("/tmp/_mint_admin_token.py", "w") as handle:
        handle.write(TOKEN_SCRIPT)
    sftp.close()
    ssh("cd /srv/contentswarm && docker compose --env-file .env restart api")
    health = ""
    for _ in range(25):
        health, _err = ssh("curl -sS -m 5 -o /dev/null -w '%{http_code}' http://127.0.0.1:5050/api/system/health || true")
        health = health.strip()
        if health == "200":
            break
        time.sleep(2)
    test_out, test_err = ssh(
        "docker exec -w /app api-dev python -c "
        "\"from test.unit.content.test_encyclopedia_recognize import test_render_share_page_shows_content_and_escapes_html; "
        "test_render_share_page_shows_content_and_escapes_html(); print('UNIT_OK')\""
    )
    out, err = ssh("docker cp /tmp/_mint_admin_token.py api-dev:/tmp/_mint_admin_token.py && docker exec -w /app api-dev python /tmp/_mint_admin_token.py")
    c.close()
    token = [line.strip() for line in out.splitlines() if line.strip().count(".") == 2]
    if not token:
        raise RuntimeError((err or out)[-400:])
    payload = json.dumps({
        "title": "20260617鸿扬家装基础材料介绍",
        "parts": [{
            "title": "第4部分:镶贴工材料",
            "items": [{"title": "海螺抹灰砂浆", "content": "用于墙面抹灰找平。"}],
        }],
    }).encode()
    request = urllib.request.Request(
        f"{BASE}/api/encyclopedia/shares",
        data=payload,
        headers={"Authorization": f"Bearer {token[-1]}", "Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        created = json.loads(response.read().decode())
    share_id = created["share"]["id"]
    with urllib.request.urlopen(f"{BASE}/api/encyclopedia/shares/{share_id}", timeout=30) as response:
        public = json.loads(response.read().decode())
    page = urllib.request.urlopen(f"{BASE}/share/encyclopedia/{share_id}", timeout=30)
    html_text = page.read().decode("utf-8", "replace")
    sharer = public.get("sharer") or {}
    footer_ok = "联系方式" in html_text and "拨打" in html_text and "tel:" in html_text and sharer.get("name", "") in html_text
    result = {
        "health": health,
        "unit": "UNIT_OK" in test_out,
        "unit_err": (test_err or test_out)[-300:] if "UNIT_OK" not in test_out else "",
        "id": share_id,
        "title": public.get("title"),
        "item": public["parts"][0]["items"][0]["title"],
        "sharer": sharer,
        "page_ok": page.status == 200 and "viewport" in html_text and "海螺抹灰砂浆" in html_text and "用于墙面抹灰找平" in html_text,
        "footer_ok": footer_ok,
    }
    print(json.dumps(result, ensure_ascii=True))
    return 0 if result["item"] == "海螺抹灰砂浆" and result["page_ok"] and result["footer_ok"] and result["unit"] and health == "200" else 1


if __name__ == "__main__":
    raise SystemExit(main())
