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
    (REPO / "web/src/views/EmployeeManageView.vue", "/srv/contentswarm/web/src/views/EmployeeManageView.vue"),
    (REPO / "web/src/layouts/AppLayout.vue", "/srv/contentswarm/web/src/layouts/AppLayout.vue"),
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


def run(c, cmd, timeout=40):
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
        raise TimeoutError(cmd[:120])
    return b"".join(chunks).decode("utf-8", "replace")


def token(c) -> str:
    sftp = c.open_sftp()
    with sftp.file("/tmp/_mint_admin_token.py", "w") as handle:
        handle.write(TOKEN_SCRIPT)
    sftp.close()
    out = run(
        c,
        "docker cp /tmp/_mint_admin_token.py api-dev:/tmp/_mint_admin_token.py && docker exec -w /app api-dev python /tmp/_mint_admin_token.py",
    )
    line = [item.strip() for item in out.splitlines() if item.strip().count(".") == 2]
    if not line:
        raise RuntimeError(out[-800:])
    return line[-1]


def main() -> int:
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=PASSWORD, timeout=20)
    try:
        sftp = c.open_sftp()
        for local, remote in FILES:
            sftp.put(str(local), remote)
        sftp.close()
        code = run(
            c,
            "curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:5173/src/views/EmployeeManageView.vue",
        ).strip()
        logs = run(c, "docker logs web-dev --since 15s 2>&1 | grep -iE 'error|Internal' | tail -n 20 || true")
        print("vite", code)
        print(logs.encode("ascii", "replace").decode())
        access = token(c)
    finally:
        c.close()

    shots = Path(__file__).resolve().parent
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1366, "height": 768})
        page.goto(f"{BASE}/login", wait_until="domcontentloaded", timeout=60000)
        page.evaluate("(value) => localStorage.setItem('user_token', value)", access)
        page.goto(f"{BASE}/model-manage/employees", wait_until="networkidle", timeout=90000)
        page.wait_for_timeout(1200)
        metrics = page.evaluate(
            """() => {
              const box = (el) => {
                if (!el) return null
                const r = el.getBoundingClientRect()
                return { left: Math.round(r.left), right: Math.round(r.right), top: Math.round(r.top), w: Math.round(r.width) }
              }
              const btn = (name) => [...document.querySelectorAll('button')].find(b => (b.innerText || '').trim() === name)
              const nav = (name) => [...document.querySelectorAll('.nav a')].find(a => (a.innerText || '').trim() === name)
              return {
                edit: box(btn('编辑')),
                rough: box([...document.querySelectorAll('.ant-table-tbody button')].find(b => /^\\d+$/.test((b.innerText || '').trim()))),
                agent: nav('智能体管理')?.className || '',
                employees: nav('员工管理')?.className || '',
                viewport: innerWidth
              }
            }"""
        )
        name = page.locator(".ant-table-tbody td", has_text="徐铁锤子").last
        name.click(timeout=8000)
        page.wait_for_timeout(800)
        metrics["row_modal"] = page.locator(".ant-modal-title").inner_text() if page.locator(".ant-modal-title").count() else ""
        page.keyboard.press("Escape")
        page.wait_for_timeout(300)
        page.screenshot(path=str(shots / "_employees_fixed.png"), full_page=False)
        Path(__file__).resolve().with_suffix(".out.txt").write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8")
        browser.close()
    print(json.dumps(metrics, ensure_ascii=True))
    ok = (
        code == "200"
        and metrics["edit"]
        and metrics["edit"]["right"] <= metrics["viewport"]
        and metrics["row_modal"]
        and "active" in metrics["employees"]
        and "active" not in metrics["agent"]
    )
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
