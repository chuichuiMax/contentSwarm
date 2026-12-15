#!/usr/bin/env python3
from __future__ import annotations

import os, time
from pathlib import Path
import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
OUT = Path(__file__).resolve().with_suffix(".out.txt")
REMOTE = r'''
import asyncio, json, os, asyncpg
TASK_ID="ct_d4f25646c11748fda6ba43e89cbe7210"
async def main():
    url=(os.environ.get("POSTGRES_URL") or "").replace("postgresql+asyncpg://","postgresql://")
    conn=await asyncpg.connect(url)
    try:
        row=await conn.fetchrow("select input_payload from agent_runs where thread_id=$1 order by created_at desc limit 1", TASK_ID)
        payload=row["input_payload"]
        if isinstance(payload,str):
            payload=json.loads(payload)
        print("TOP_KEYS", list(payload.keys()))
        print("HAS_USER_REQUEST", "user_request" in payload, type(payload.get("user_request")).__name__)
        ur=payload.get("user_request")
        if isinstance(ur,str):
            print("UR_HEAD", ur[:200])
            try:
                data=json.loads(ur)
                print("UR_BV", data.get("businessVariables"))
                print("UR_TYPE", data.get("contentType"))
            except Exception as e:
                print("UR_PARSE_ERR", e)
        brief=payload.get("content_brief") or {}
        print("BRIEF_KEYS", list(brief.keys())[:40])
        print("BRIEF_BV_KEYS", list((brief.get("business_variables") or {}).keys())[:20])
    finally:
        await conn.close()
asyncio.run(main())
'''

def run(c,cmd,timeout=60):
    chan=c.get_transport().open_session(); chan.settimeout(timeout); chan.exec_command(cmd)
    chunks=[]; deadline=time.time()+timeout
    while time.time()<deadline:
        if chan.recv_ready(): chunks.append(chan.recv(65535))
        if chan.recv_stderr_ready(): chunks.append(chan.recv_stderr(65535))
        if chan.exit_status_ready():
            while chan.recv_ready(): chunks.append(chan.recv(65535))
            while chan.recv_stderr_ready(): chunks.append(chan.recv_stderr(65535))
            break
        time.sleep(0.05)
    else:
        chan.close(); raise TimeoutError(cmd[:80])
    return b"".join(chunks).decode("utf-8","replace")

def main():
    c=paramiko.SSHClient(); c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=PASSWORD, timeout=20)
    try:
        sftp=c.open_sftp()
        with sftp.file("/tmp/_d4f_keys.py","w") as f: f.write(REMOTE)
        sftp.close()
        out=run(c,"docker cp /tmp/_d4f_keys.py api-dev:/tmp/_d4f_keys.py && timeout 60 docker exec -w /app api-dev python /tmp/_d4f_keys.py")
        OUT.write_text(out, encoding="utf-8")
        print(out.encode("ascii","replace").decode("ascii"))
    finally:
        c.close()
if __name__=="__main__":
    main()
