#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import time
from pathlib import Path

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
OUT = Path(__file__).resolve().parents[2] / "backend" / "data" / "_beichen_delta_projects.json"

ERP_CODES = [
    "L00003371",
    "L00004096",
    "L00005577",
    "L00007969",
    "L00007970",
    "L00007971",
    "L00008300",
    "L00008362",
    "L00009269",
    "L43010519487",
    "L43010519651",
    "L43010519845",
    "L43010520003",
]

REMOTE = f'''
import asyncio, os, json, asyncpg

CODES = {json.dumps(ERP_CODES, ensure_ascii=False)}

async def main():
    url = os.environ["POSTGRES_URL"].replace("postgresql+asyncpg://", "postgresql://")
    conn = await asyncpg.connect(url)
    estates = await conn.fetch(
        """
        select id, code, name, alias, address, city_name, district_name
        from estate_informations
        where code = any($1::text[])
        order by code
        """,
        CODES,
    )
    projects = await conn.fetch(
        """
        select p.id, p.code, p.address, p.project_status_id, p.project_status_name,
               p.estate_information_code,
               p.desiginer_name, p.project_manager_name,
               p.store_name, p.created_at
        from project_informations p
        where p.status = 1
          and p.estate_information_code = any($1::text[])
        order by p.estate_information_code, p.project_status_id, p.id
        """,
        CODES,
    )
    by_status = await conn.fetch(
        """
        select estate_information_code, project_status_id, project_status_name, count(*)::int as n
        from project_informations
        where status = 1 and estate_information_code = any($1::text[])
        group by 1, 2, 3
        order by 1, 2
        """,
        CODES,
    )
    building = await conn.fetchval(
        """
        select row_to_json(b)::text from estate_buildings b
        where b.code in ('F2710697498', 'f2710697498')
        limit 1
        """
    )
    await conn.close()
    def rowdict(r):
        d = dict(r)
        for k, v in d.items():
            if hasattr(v, "isoformat"):
                d[k] = v.isoformat()
        return d
    payload = {{
        "fang": {{"code": "F2710697498", "name": "北辰三角洲"}},
        "erp_estate_codes": CODES,
        "estate_informations": [rowdict(r) for r in estates],
        "summary_by_estate_and_status": [rowdict(r) for r in by_status],
        "project_count": len(projects),
        "projects": [rowdict(r) for r in projects],
        "estate_building_row": json.loads(building) if building else None,
    }}
    print(json.dumps(payload, ensure_ascii=False))

asyncio.run(main())
'''


def run(c, cmd: str, timeout: int = 120) -> str:
    chan = c.get_transport().open_session()
    chan.settimeout(timeout)
    chan.exec_command(cmd)
    chunks: list[bytes] = []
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
    return b"".join(chunks).decode("utf-8", "replace")


def main() -> int:
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(HOST, username="root", password=PASSWORD, timeout=20)
    sftp = client.open_sftp()
    with sftp.file("/tmp/_query_beichen_projects.py", "w") as f:
        f.write(REMOTE)
    sftp.close()
    out = run(
        client,
        "docker cp /tmp/_query_beichen_projects.py api-dev:/tmp/_query_beichen_projects.py && "
        "docker exec -w /app api-dev python /tmp/_query_beichen_projects.py",
        timeout=180,
    )
    client.close()
    # strip tracebacks if any
    if out.strip().startswith("{"):
        OUT.write_text(out.strip(), encoding="utf-8")
        data = json.loads(out.strip())
        print(
            json.dumps(
                {
                    "estate_rows": len(data["estate_informations"]),
                    "project_count": data["project_count"],
                    "summary": data["summary_by_estate_and_status"],
                    "building_units": data.get("estate_building_row", {})
                    and {
                        "design": data["estate_building_row"].get("design_units"),
                        "building": data["estate_building_row"].get("building_units"),
                        "completed": data["estate_building_row"].get("completed_units"),
                    },
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        print("full_json", OUT)
    else:
        print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())