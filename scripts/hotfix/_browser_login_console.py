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
import json
from playwright.sync_api import sync_playwright

errors = []
logs = []
failed = []

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    page = browser.new_page()
    page.on("console", lambda msg: logs.append({"type": msg.type, "text": msg.text[:500]}))
    page.on("pageerror", lambda err: errors.append(str(err)[:800]))
    page.on("requestfailed", lambda req: failed.append({"url": req.url[:200], "err": (req.failure or "")[:200]}))
    page.goto("http://127.0.0.1:8080/login", wait_until="networkidle", timeout=60000)
    page.wait_for_timeout(3000)
    html = page.content()
    title = page.title()
    app_html = page.locator("#app").inner_html() if page.locator("#app").count() else ""
    print(json.dumps({
        "title": title,
        "app_len": len(app_html),
        "app_preview": app_html[:400],
        "errors": errors[:20],
        "failed": failed[:30],
        "console": [x for x in logs if x["type"] in ("error", "warning")][:30],
        "body_len": len(html),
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
        with sftp.file("/tmp/_browser_login_console.py", "w") as f:
            f.write(REMOTE)
        sftp.close()
        # ensure playwright exists on host or in a temp container
        prep = run(
            c,
            "python3 -c 'import playwright' 2>/dev/null || pip3 install -q playwright 2>&1 | tail -5; "
            "python3 -m playwright install chromium 2>&1 | tail -20",
            timeout=300,
        )
        out = run(
            c,
            "timeout 90 python3 /tmp/_browser_login_console.py",
            timeout=120,
        )
        text = prep[-1500:] + "\n===browser===\n" + out
        OUT.write_text(text, encoding="utf-8")
        print(text.encode("ascii", "replace").decode("ascii")[-5000:])
        return 0
    finally:
        c.close()


if __name__ == "__main__":
    raise SystemExit(main())
