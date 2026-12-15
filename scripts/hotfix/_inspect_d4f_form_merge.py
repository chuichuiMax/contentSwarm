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
from yuxi.content_cover.ai_cover_prompt import (
    normalize_cover_form_values,
    build_site_header_lines,
    materialize_ai_cover_prompt,
    ai_cover_prompt_body_for_catalog,
    _cover_form_text,
)

TASK_ID="ct_d4f25646c11748fda6ba43e89cbe7210"

async def main():
    url=(os.environ.get("POSTGRES_URL") or "").replace("postgresql+asyncpg://","postgresql://")
    conn=await asyncpg.connect(url)
    try:
        row=await conn.fetchrow("select input_payload from agent_runs where thread_id=$1 order by created_at desc limit 1", TASK_ID)
        payload=row["input_payload"]
        if isinstance(payload,str): payload=json.loads(payload)
        brief=payload.get("content_brief") or {}
        form_values = normalize_cover_form_values({
            **(brief.get("business_variables") or {}),
            **(brief.get("form_values") or {}),
            "user_request": payload.get("user_request") or brief.get("user_request") or (brief.get("business_variables") or {}).get("user_request"),
            "original_user_request": brief.get("original_user_request"),
        })
        keys=["工地地址","楼盘信息","楼盘名称","所在区域","外框面积","面积","建筑面积","设计风格","项目风格","目标人群","scene","location","case_subtitle"]
        print("FIELDS", {k: form_values.get(k) for k in keys})
        print("SITE", _cover_form_text(form_values, "工地地址", "楼盘信息", "楼盘名称"))
        print("AREA", _cover_form_text(form_values, "外框面积", "面积", "建筑面积"))
        print("STYLE", _cover_form_text(form_values, "设计风格", "项目风格"))
        print("REGION", _cover_form_text(form_values, "所在区域"))
        print("AUDIENCE", _cover_form_text(form_values, "目标人群"))
        line1,line2=build_site_header_lines(title="t", subtitle="s", form_values=form_values)
        print("LINES", line1, "|", line2)
        live=materialize_ai_cover_prompt(ai_cover_prompt_body_for_catalog("p12"), title="t", subtitle="s", form_values=form_values)
        for marker in ["中建钰山湖","意式轻奢","桃李九章","雅致现代","145","芙蓉区","毛坯"]:
            print("HAS", marker, marker in live)
    finally:
        await conn.close()
asyncio.run(main())
'''

def run(c,cmd,timeout=90):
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
        with sftp.file("/tmp/_d4f_merge.py","w") as f: f.write(REMOTE)
        sftp.close()
        out=run(c,"docker cp /tmp/_d4f_merge.py api-dev:/tmp/_d4f_merge.py && timeout 60 docker exec -w /app api-dev python /tmp/_d4f_merge.py")
        OUT.write_text(out, encoding="utf-8")
        print(out.encode("ascii","replace").decode("ascii"))
    finally:
        c.close()
if __name__=="__main__":
    main()
