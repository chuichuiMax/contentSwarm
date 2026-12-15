#!/usr/bin/env python3
from __future__ import annotations

import os
import time
from pathlib import Path

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
OUT = Path(__file__).resolve().with_suffix(".out.txt")

REMOTE = r'''
import json, subprocess, textwrap
from playwright.sync_api import sync_playwright

token = subprocess.check_output([
    "docker", "exec", "-w", "/app", "api-dev", "python", "-c",
    textwrap.dedent("""
    import asyncio, os
    from yuxi.utils.auth_utils import AuthUtils
    import asyncpg
    async def main():
        url = (os.environ.get("POSTGRES_URL") or "").replace("postgresql+asyncpg://", "postgresql://")
        conn = await asyncpg.connect(url)
        row = await conn.fetchrow("select id, username, role from users where role in ('admin','superadmin') order by id asc limit 1")
        await conn.close()
        print(AuthUtils.create_access_token({"sub": str(row["id"])}))
    asyncio.run(main())
    """)
], text=True).strip().splitlines()[-1]

errors, logs, failed = [], [], []
with sync_playwright() as p:
    browser = p.chromium.launch(headless=True, args=["--no-sandbox"])
    page = browser.new_page(viewport={"width": 1440, "height": 900})
    page.on("console", lambda msg: logs.append({"type": msg.type, "text": msg.text[:400]}) if msg.type in ("error", "warning") else None)
    page.on("pageerror", lambda err: errors.append(str(err)[:800]))
    page.on("requestfailed", lambda req: failed.append({"url": req.url[:180], "err": str(req.failure)[:180]}))
    page.goto("http://127.0.0.1:8080/login", wait_until="domcontentloaded", timeout=60000)
    page.evaluate("(token) => localStorage.setItem('user_token', token)", token)
    page.goto("http://127.0.0.1:8080/model-manage/employees", wait_until="networkidle", timeout=90000)
    page.wait_for_timeout(2500)
    before = page.evaluate("""() => ({
      href: location.href,
      text: (document.body.innerText || '').slice(0, 800),
      buttons: [...document.querySelectorAll('button')].map(b => b.innerText.trim()).filter(Boolean).slice(0, 30),
      masks: document.querySelectorAll('.ant-modal-mask, .ant-spin-spinning').length
    })""")
    click = {}
    add = page.get_by_role("button", name="新增员工")
    if add.count():
        add.first.click(timeout=5000)
        page.wait_for_timeout(1500)
        click["add_modal"] = page.locator(".ant-modal").count()
        click["add_visible_text"] = "员工编码" in (page.locator("body").inner_text() or "")
    else:
        click["add_found"] = False
    after = page.evaluate("""() => ({
      href: location.href,
      text: (document.body.innerText || '').slice(0, 400)
    })""")
    print(json.dumps({
      "before": before,
      "click": click,
      "after": after,
      "errors": errors[:15],
      "console": logs[:20],
      "failed": failed[:15],
    }, ensure_ascii=False, indent=2))
    browser.close()
'''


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
        raise TimeoutError(cmd[:120])
    return b"".join(chunks).decode("utf-8", "replace")


def main() -> int:
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=PASSWORD, timeout=20)
    try:
        sftp = c.open_sftp()
        with sftp.file("/tmp/_browser_employees_click.py", "w") as handle:
            handle.write(REMOTE)
        sftp.close()
        out = run(c, "timeout 120 python3 /tmp/_browser_employees_click.py", timeout=140)
        OUT.write_text(out, encoding="utf-8")
        print(out.encode("ascii", "replace").decode()[:6000])
        return 0 if "before" in out else 1
    finally:
        c.close()


if __name__ == "__main__":
    raise SystemExit(main())
