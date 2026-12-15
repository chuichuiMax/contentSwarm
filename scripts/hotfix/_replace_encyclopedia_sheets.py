#!/usr/bin/env python3
"""Replace the four sheet images of the materials encyclopedia file."""
from __future__ import annotations

import hashlib
import os
import textwrap
from pathlib import Path

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
FILE_ID = "819a4d39-cf45-40e6-838a-35f744f78c61"
ASSETS = Path(r"C:\Users\10533\.cursor\projects\c-hirunAI-cowxiao-contentSwarm\assets")
SOURCES = {
    1: ASSETS / "c__Users_10533_AppData_Roaming_Cursor_User_workspaceStorage_4a2de301de40361909aa779f4e023bab_images_______1_-828a324f-425f-485b-ac5b-2d2876615147.png",
    2: ASSETS / "c__Users_10533_AppData_Roaming_Cursor_User_workspaceStorage_4a2de301de40361909aa779f4e023bab_images______1_-b7681beb-1959-4ce4-99e7-6694ad15d4a3.png",
    3: ASSETS / "c__Users_10533_AppData_Roaming_Cursor_User_workspaceStorage_4a2de301de40361909aa779f4e023bab_images________1_-c247b292-94b0-4925-a375-8271783cad33.png",
    4: ASSETS / "c__Users_10533_AppData_Roaming_Cursor_User_workspaceStorage_4a2de301de40361909aa779f4e023bab_images_composer-annotation-53944d69-0496-4749-b5cd-6d42dfe84045.png",
}
TITLES = {1: "涂裱工材料", 2: "水电、防水材料", 3: "现场木工材料", 4: "镶贴工材料"}
SCRIPT = textwrap.dedent(
    f"""
    import asyncio, json, os
    from pathlib import Path
    import asyncpg
    from yuxi.storage.minio.client import get_minio_client

    FILE_ID = "{FILE_ID}"
    TITLES = {{1: "涂裱工材料", 2: "水电、防水材料", 3: "现场木工材料", 4: "镶贴工材料"}}

    async def main():
        client = get_minio_client()
        uploaded = []
        for index, title in TITLES.items():
            data = Path(f"/tmp/encyclopedia_sheet_{{index}}.png").read_bytes()
            object_name = f"encyclopedia/{{FILE_ID}}/{{index}}-20261208.png"
            await client.aupload_file("public", object_name, data, content_type="image/png")
            try:
                await asyncio.to_thread(client.client.remove_object, "public", f"encyclopedia/{{FILE_ID}}/{{index}}.png")
            except Exception as exc:
                uploaded.append({{"index": index, "remove_error": str(exc)}})
            uploaded.append({{"index": index, "title": title, "bytes": len(data), "object": object_name}})
        url = (os.environ.get("POSTGRES_URL") or "").replace("postgresql+asyncpg://", "postgresql://")
        conn = await asyncpg.connect(url)
        row = await conn.fetchrow("select outline from encyclopedia_files where id = $1", FILE_ID)
        outline = row["outline"]
        if isinstance(outline, str):
            outline = json.loads(outline)
        sheets = []
        for index, title in TITLES.items():
            sheets.append({{
                "title": title,
                "url": f"/public/encyclopedia/{{FILE_ID}}/{{index}}-20261208.png",
            }})
        outline["sheets"] = sheets
        await conn.execute(
            "update encyclopedia_files set outline = $2::json where id = $1",
            FILE_ID,
            json.dumps(outline, ensure_ascii=False),
        )
        saved = await conn.fetchval("select outline from encyclopedia_files where id = $1", FILE_ID)
        await conn.close()
        if isinstance(saved, str):
            saved = json.loads(saved)
        print(json.dumps({{"uploaded": uploaded, "sheets": saved.get("sheets")}}, ensure_ascii=True))

    asyncio.run(main())
    """
)


def main() -> None:
    hashes = {}
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(HOST, username="root", password=PASSWORD, timeout=20)
    sftp = client.open_sftp()
    for index, path in SOURCES.items():
        data = path.read_bytes()
        hashes[index] = hashlib.sha256(data).hexdigest()
        with sftp.file(f"/tmp/encyclopedia_sheet_{index}.png", "wb") as handle:
            handle.write(data)
    with sftp.file("/tmp/_replace_encyclopedia_sheets.py", "w") as handle:
        handle.write(SCRIPT)
    sftp.close()
    _, stdout, stderr = client.exec_command(
        "docker cp /tmp/encyclopedia_sheet_1.png api-dev:/tmp/encyclopedia_sheet_1.png && "
        "docker cp /tmp/encyclopedia_sheet_2.png api-dev:/tmp/encyclopedia_sheet_2.png && "
        "docker cp /tmp/encyclopedia_sheet_3.png api-dev:/tmp/encyclopedia_sheet_3.png && "
        "docker cp /tmp/encyclopedia_sheet_4.png api-dev:/tmp/encyclopedia_sheet_4.png && "
        "docker cp /tmp/_replace_encyclopedia_sheets.py api-dev:/tmp/_replace_encyclopedia_sheets.py && "
        "docker exec -w /app -e PYTHONPATH=/app/package api-dev python /tmp/_replace_encyclopedia_sheets.py",
        timeout=90,
    )
    print(stdout.read().decode("utf-8", "replace"))
    err = stderr.read().decode("utf-8", "replace")
    if err.strip():
        print(err[-1200:])
    print("LOCAL", json_hashes(hashes))
    client.close()


def json_hashes(hashes: dict[int, str]) -> str:
    import json

    return json.dumps({TITLES[index]: digest for index, digest in hashes.items()}, ensure_ascii=True)


if __name__ == "__main__":
    main()
