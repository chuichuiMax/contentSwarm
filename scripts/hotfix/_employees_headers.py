#!/usr/bin/env python3
import json, os, textwrap
from pathlib import Path
import paramiko
from playwright.sync_api import sync_playwright
HOST, PASSWORD, BASE = "172.16.103.15", os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@", "http://124.232.148.28:8080"
TOKEN = textwrap.dedent("""
import asyncio, os
from yuxi.utils.auth_utils import AuthUtils
import asyncpg
async def main():
    url = (os.environ.get('POSTGRES_URL') or '').replace('postgresql+asyncpg://','postgresql://')
    conn = await asyncpg.connect(url)
    row = await conn.fetchrow("select id from users where role in ('admin','superadmin') order by id asc limit 1")
    await conn.close()
    print(AuthUtils.create_access_token({'sub': str(row['id'])}))
asyncio.run(main())
""")

def run(c, cmd, timeout=40):
    chan = c.get_transport().open_session(); chan.settimeout(timeout); chan.exec_command(cmd)
    import time
    chunks=[]; deadline=time.time()+timeout
    while time.time()<deadline:
        if chan.recv_ready(): chunks.append(chan.recv(65535))
        if chan.recv_stderr_ready(): chunks.append(chan.recv_stderr(65535))
        if chan.exit_status_ready():
            while chan.recv_ready(): chunks.append(chan.recv(65535))
            break
        time.sleep(0.05)
    return b''.join(chunks).decode('utf-8','replace')

c=paramiko.SSHClient(); c.set_missing_host_key_policy(paramiko.AutoAddPolicy()); c.connect(HOST, username='root', password=PASSWORD, timeout=20)
sftp=c.open_sftp()
with sftp.file('/tmp/_mint_admin_token.py','w') as f: f.write(TOKEN)
sftp.close()
out=run(c,"docker cp /tmp/_mint_admin_token.py api-dev:/tmp/_mint_admin_token.py && docker exec -w /app api-dev python /tmp/_mint_admin_token.py")
c.close()
token=[x.strip() for x in out.splitlines() if x.strip().count('.')==2][-1]
with sync_playwright() as p:
    b=p.chromium.launch(headless=True)
    page=b.new_page(viewport={'width':1366,'height':768})
    page.goto(BASE+'/login', wait_until='domcontentloaded')
    page.evaluate("(v)=>localStorage.setItem('user_token', v)", token)
    page.goto(BASE+'/model-manage/employees', wait_until='networkidle')
    page.wait_for_timeout(800)
    data=page.evaluate("""() => {
      const headers = [...document.querySelectorAll('.ant-table-thead th')].map(th => {
        const r = th.getBoundingClientRect()
        return { t: (th.innerText||'').replace(/\\s+/g,' ').trim().slice(0,12), left: Math.round(r.left), w: Math.round(r.width), h: Math.round(r.height) }
      })
      const scroller = document.querySelector('.ant-table-body') || document.querySelector('.ant-table-content')
      return { headers, client: scroller?.clientWidth, scroll: scroller?.scrollWidth, cls: scroller?.className }
    }""")
    Path(__file__).with_suffix('.out.txt').write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    b.close()
print('ok')
