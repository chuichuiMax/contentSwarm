#!/usr/bin/env python3
"""Import Fang.com loupan rows into the test estate list, skipping existing names."""
from __future__ import annotations

import json
import os
import re
import textwrap
from pathlib import Path

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
SOURCE = Path(r"C:\hirunAI\Scrapling\hunan_loupan.jsonl")
DISTRICT = {
    "开福": "开福区",
    "天心": "天心区",
    "雨花": "雨花区",
    "岳麓": "岳麓区",
    "芙蓉": "芙蓉区",
    "望城": "望城区",
    "长沙县": "长沙县",
    "浏阳": "浏阳市",
    "宁乡": "宁乡市",
}
REMOTE = textwrap.dedent(
    """
    import asyncio, json, os, uuid
    from datetime import datetime, timezone
    import asyncpg

    async def main():
        rows = json.load(open("/tmp/hunan_loupan_rows.json", encoding="utf-8"))
        url = (os.environ.get("POSTGRES_URL") or "").replace("postgresql+asyncpg://", "postgresql://")
        conn = await asyncpg.connect(url)
        existing = {row["name"] for row in await conn.fetch("select name from estate_buildings")}
        codes = {row["code"] for row in await conn.fetch("select code from estate_buildings")}
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        added, skipped = [], []
        for row in rows:
            if row["name"] in existing:
                skipped.append(row["name"])
                continue
            code = row["code"]
            if code in codes:
                code = f"{code}-{uuid.uuid4().hex[:4].upper()}"
            await conn.execute(
                \"\"\"
                insert into estate_buildings (
                    id, code, name, alias, source, province, city, district, address,
                    attr, type, company, creator, developer, property_company, price_per_sqm,
                    design_units, building_units, completed_units, enabled, created_by, created_at, updated_at
                ) values (
                    $1,$2,$3,'', $4,'湖南省',$5,$6,$7,
                    $8,$9,'','','','暂无资料',$10,
                    0,0,0,true,'import',$11,$11
                )
                \"\"\",
                str(uuid.uuid4()), code, row["name"], row["source"], row["city"], row["district"],
                row["address"], row["attr"], row["type"], row["price"], now,
            )
            existing.add(row["name"])
            codes.add(code)
            added.append(row["name"])
        total = await conn.fetchval("select count(*) from estate_buildings")
        await conn.close()
        print(json.dumps({
            "added": len(added),
            "skipped": len(skipped),
            "skipped_names": skipped[:12],
            "total": total,
            "sample": added[:5],
        }, ensure_ascii=True))

    asyncio.run(main())
    """
)


def city_name(value: str) -> str:
    text = (value or "").strip() or "长沙"
    return text if text.endswith("市") else f"{text}市"


def district_name(address: str) -> tuple[str, str]:
    match = re.match(r"^\s*\[([^[\]]+)\]\s*", address or "")
    if not match:
        return "", (address or "").strip()[:255]
    raw = match.group(1).strip()
    rest = (address or "")[match.end() :].strip()
    return DISTRICT.get(raw, raw)[:32], rest[:255]


def price_value(value: str) -> str:
    text = (value or "").strip()
    if not text or "待定" in text:
        return "价格待定"
    match = re.search(r"(\d+)\s*元/㎡", text)
    if match:
        return match.group(1)
    return text[:32]


def sale_attr(tags: str) -> str:
    first = (tags or "").split()
    if first and first[0] == "在售":
        return "现盘"
    if first and first[0] == "待售":
        return "期盘"
    return "重点楼盘"


def building_type(tags: str) -> str:
    text = tags or ""
    if "装修交付" in text or "精装" in text:
        return "精装"
    return "毛坯"


def rows() -> list[dict]:
    seen: set[str] = set()
    prepared = []
    for line in SOURCE.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        item = json.loads(line)
        name = str(item.get("name") or "").strip()[:120]
        if not name or name in seen:
            continue
        seen.add(name)
        district, address = district_name(str(item.get("address") or ""))
        prepared.append(
            {
                "code": f"F{str(item.get('id') or '').strip()}"[:64] or f"F{len(prepared)}",
                "name": name,
                "source": "房天下",
                "city": city_name(str(item.get("city") or "")),
                "district": district,
                "address": address,
                "attr": sale_attr(str(item.get("tags") or "")),
                "type": building_type(str(item.get("tags") or "")),
                "price": price_value(str(item.get("price") or "")),
            }
        )
    return prepared


def main() -> int:
    payload = rows()
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(HOST, username="root", password=PASSWORD, timeout=20)
    sftp = client.open_sftp()
    with sftp.file("/tmp/hunan_loupan_rows.json", "w") as handle:
        handle.write(json.dumps(payload, ensure_ascii=False))
    with sftp.file("/tmp/_import_hunan_loupan.py", "w") as handle:
        handle.write(REMOTE)
    sftp.close()
    _, stdout, stderr = client.exec_command(
        "docker cp /tmp/hunan_loupan_rows.json api-dev:/tmp/hunan_loupan_rows.json && "
        "docker cp /tmp/_import_hunan_loupan.py api-dev:/tmp/_import_hunan_loupan.py && "
        "docker exec -w /app api-dev python /tmp/_import_hunan_loupan.py",
        timeout=120,
    )
    print(stdout.read().decode("utf-8", "replace"))
    err = stderr.read().decode("utf-8", "replace")
    if err.strip():
        print(err[-800:])
    client.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
