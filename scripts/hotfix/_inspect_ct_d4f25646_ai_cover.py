#!/usr/bin/env python3
from __future__ import annotations

import os
import time
from pathlib import Path

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
OUT = Path(__file__).resolve().with_suffix(".out.txt")
TASK_ID = "ct_d4f25646c11748fda6ba43e89cbe7210"

REMOTE = r'''
import asyncio, json, os, asyncpg

TASK_ID = "ct_d4f25646c11748fda6ba43e89cbe7210"

def short(obj, n=2000):
    return json.dumps(obj, ensure_ascii=False, default=str)[:n]

async def main():
    url = (os.environ.get("POSTGRES_URL") or "").replace("postgresql+asyncpg://", "postgresql://")
    conn = await asyncpg.connect(url)
    try:
        task = await conn.fetchrow(
            """
            select id, uid, status, content_type_code, content_type_name,
                   title, brief, form_values, business_variables, visual_material,
                   created_at, updated_at
            from content_tasks where id=$1
            """,
            TASK_ID,
        )
        if not task:
            # try alternate table/columns
            cols = await conn.fetch(
                """
                select column_name from information_schema.columns
                where table_name='content_tasks' order by ordinal_position
                """
            )
            print("TASK_COLS", [r["column_name"] for r in cols])
            task = await conn.fetchrow("select * from content_tasks where id=$1", TASK_ID)
        print("TASK", short(dict(task) if task else None, 4000))

        runs = await conn.fetch(
            """
            select id, status, error_message, input_payload, output_payload, created_at, updated_at
            from agent_runs
            where thread_id=$1
            order by created_at desc
            limit 5
            """,
            TASK_ID,
        )
        print("RUNS", len(runs))
        for row in runs:
            d = dict(row)
            payload = d.get("input_payload")
            if isinstance(payload, str):
                try: payload = json.loads(payload)
                except Exception: payload = {"_raw": payload[:300]}
            brief = (payload or {}).get("content_brief") if isinstance(payload, dict) else None
            visual = (payload or {}).get("visual_material") if isinstance(payload, dict) else None
            print("RUN", short({
                "id": d.get("id"),
                "status": d.get("status"),
                "error": d.get("error_message"),
                "created_at": d.get("created_at"),
                "visual": visual,
                "brief_keys": list(brief.keys()) if isinstance(brief, dict) else type(brief).__name__,
                "business_variables": (brief or {}).get("business_variables") if isinstance(brief, dict) else None,
                "form_values": (brief or {}).get("form_values") if isinstance(brief, dict) else None,
                "typeName": (brief or {}).get("typeName") or (brief or {}).get("content_type_name") if isinstance(brief, dict) else None,
            }, 3500))
            out = d.get("output_payload")
            if isinstance(out, str):
                try: out = json.loads(out)
                except Exception: out = {"_raw": out[:300]}
            if isinstance(out, dict):
                print("OUT", short({
                    "keys": list(out.keys())[:40],
                    "title": out.get("title"),
                    "subtitle": out.get("subtitle"),
                    "cover": out.get("cover") or out.get("cover_result") or out.get("ai_cover"),
                }, 2000))

        # cover jobs linked to task
        cover_cols = await conn.fetch(
            """
            select table_name from information_schema.tables
            where table_schema='public' and table_name ilike '%cover%'
            order by table_name
            """
        )
        print("COVER_TABLES", [r["table_name"] for r in cover_cols])
        for table in ["content_cover_jobs", "cover_jobs", "content_covers"]:
            exists = await conn.fetchval(
                "select 1 from information_schema.tables where table_schema='public' and table_name=$1",
                table,
            )
            if not exists:
                continue
            cols = [r["column_name"] for r in await conn.fetch(
                "select column_name from information_schema.columns where table_name=$1",
                table,
            )]
            print(f"{table}_COLS", cols[:40])
            qcols = [c for c in cols if c in {
                "id","status","mode","prompt","title","subtitle","content_task_id",
                "parameters","result","error_message","created_at","render_prompt_text",
                "form_values","source_asset_ids"
            }]
            if "content_task_id" in cols:
                rows = await conn.fetch(
                    f"select {', '.join(qcols)} from {table} where content_task_id=$1 order by created_at desc limit 5",
                    TASK_ID,
                )
                print(f"{table}_ROWS", len(rows))
                for r in rows:
                    print(table, short(dict(r), 3000))
    finally:
        await conn.close()

asyncio.run(main())
'''


def run(c, cmd, timeout=120):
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
        with sftp.file("/tmp/_inspect_d4f25646.py", "w") as f:
            f.write(REMOTE)
        sftp.close()
        out = run(
            c,
            "docker cp /tmp/_inspect_d4f25646.py api-dev:/tmp/_inspect_d4f25646.py && "
            "timeout 90 docker exec -w /app api-dev python /tmp/_inspect_d4f25646.py",
            timeout=120,
        )
        OUT.write_text(out, encoding="utf-8")
        print(out.encode("ascii", "replace").decode("ascii")[-8000:])
        return 0
    finally:
        c.close()


if __name__ == "__main__":
    raise SystemExit(main())
