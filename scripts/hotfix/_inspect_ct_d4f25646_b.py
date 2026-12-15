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
import asyncio, json, os, asyncpg

TASK_ID = "ct_d4f25646c11748fda6ba43e89cbe7210"

def short(obj, n=3500):
    return json.dumps(obj, ensure_ascii=False, default=str)[:n]

async def main():
    url = (os.environ.get("POSTGRES_URL") or "").replace("postgresql+asyncpg://", "postgresql://")
    conn = await asyncpg.connect(url)
    try:
        task_cols = [r["column_name"] for r in await conn.fetch(
            "select column_name from information_schema.columns where table_name='content_tasks' order by ordinal_position"
        )]
        print("TASK_COLS", task_cols)
        task = await conn.fetchrow("select * from content_tasks where id=$1", TASK_ID)
        print("TASK", short(dict(task) if task else None, 5000))

        run_cols = [r["column_name"] for r in await conn.fetch(
            "select column_name from information_schema.columns where table_name='agent_runs' order by ordinal_position"
        )]
        print("RUN_COLS", run_cols)
        runs = await conn.fetch(
            "select * from agent_runs where thread_id=$1 order by created_at desc nulls last limit 5",
            TASK_ID,
        )
        print("RUNS", len(runs))
        for row in runs:
            d = dict(row)
            payload = d.get("input_payload")
            if isinstance(payload, str):
                try: payload = json.loads(payload)
                except Exception: payload = {"_raw": str(payload)[:300]}
            brief = payload.get("content_brief") if isinstance(payload, dict) else None
            visual = payload.get("visual_material") if isinstance(payload, dict) else None
            bv = None
            fv = None
            if isinstance(brief, dict):
                bv = brief.get("business_variables") or brief.get("businessVariables")
                fv = brief.get("form_values") or brief.get("formValues")
            print("RUN_META", short({
                "id": d.get("id"),
                "status": d.get("status"),
                "error_message": d.get("error_message"),
                "created_at": d.get("created_at"),
                "visual_material": visual,
            }, 2500))
            print("BRIEF_VARS", short({
                "typeName": (brief or {}).get("typeName") if isinstance(brief, dict) else None,
                "content_type_name": (brief or {}).get("content_type_name") if isinstance(brief, dict) else None,
                "business_variables": bv,
                "form_values": fv,
                "brief_keys": list(brief.keys())[:50] if isinstance(brief, dict) else None,
            }, 4000))

        # cover generate jobs
        for table in ["content_cover_jobs", "cover_generate_jobs", "content_cover_assets"]:
            exists = await conn.fetchval(
                "select 1 from information_schema.tables where table_schema='public' and table_name=$1",
                table,
            )
            print("TABLE", table, bool(exists))
            if not exists:
                continue
            cols = [r["column_name"] for r in await conn.fetch(
                "select column_name from information_schema.columns where table_name=$1 order by ordinal_position",
                table,
            )]
            print(table, "COLS", cols)
            if "content_task_id" in cols:
                rows = await conn.fetch(
                    f"select * from {table} where content_task_id=$1 order by created_at desc nulls last limit 5",
                    TASK_ID,
                )
                print(table, "N", len(rows))
                for r in rows:
                    print(table, short(dict(r), 4000))

        # also search cover jobs by like on parameters/prompt
        job_tables = await conn.fetch(
            "select table_name from information_schema.tables where table_schema='public' and (table_name ilike '%cover%job%' or table_name ilike '%cover_generate%') order by 1"
        )
        print("JOB_TABLES", [r["table_name"] for r in job_tables])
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
        with sftp.file("/tmp/_inspect_d4f_b.py", "w") as f:
            f.write(REMOTE)
        sftp.close()
        out = run(
            c,
            "docker cp /tmp/_inspect_d4f_b.py api-dev:/tmp/_inspect_d4f_b.py && "
            "timeout 90 docker exec -w /app api-dev python /tmp/_inspect_d4f_b.py",
            timeout=120,
        )
        OUT.write_text(out, encoding="utf-8")
        print(out.encode("utf-8", "replace").decode("utf-8", "replace")[-9000:])
        return 0
    finally:
        c.close()


if __name__ == "__main__":
    raise SystemExit(main())
