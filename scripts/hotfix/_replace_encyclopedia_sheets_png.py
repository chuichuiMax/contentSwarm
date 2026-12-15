#!/usr/bin/env python3
"""Re-upload the sheet images as real PNG files."""
from __future__ import annotations

import hashlib
import io
import os
import textwrap
from pathlib import Path

import paramiko
from PIL import Image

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
SCRIPT = textwrap.dedent(
    f"""
    import asyncio
    from pathlib import Path
    from yuxi.storage.minio.client import get_minio_client

    FILE_ID = "{FILE_ID}"

    async def main():
        client = get_minio_client()
        for index in range(1, 5):
            data = Path(f"/tmp/encyclopedia_sheet_{{index}}.png").read_bytes()
            object_name = f"encyclopedia/{{FILE_ID}}/{{index}}-20261208.png"
            await client.aupload_file("public", object_name, data, content_type="image/png")
            print(index, len(data), data[:8])

    asyncio.run(main())
    """
)


def png_bytes(path: Path) -> bytes:
    image = Image.open(path).convert("RGB")
    buffer = io.BytesIO()
    image.save(buffer, format="PNG", optimize=True)
    return buffer.getvalue()


def main() -> None:
    payloads = {index: png_bytes(path) for index, path in SOURCES.items()}
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(HOST, username="root", password=PASSWORD, timeout=20)
    sftp = client.open_sftp()
    for index, data in payloads.items():
        with sftp.file(f"/tmp/encyclopedia_sheet_{index}.png", "wb") as handle:
            handle.write(data)
        print("local", index, len(data), hashlib.sha256(data).hexdigest(), data[:8])
    with sftp.file("/tmp/_replace_encyclopedia_sheets_png.py", "w") as handle:
        handle.write(SCRIPT)
    sftp.close()
    _, stdout, stderr = client.exec_command(
        "docker cp /tmp/encyclopedia_sheet_1.png api-dev:/tmp/encyclopedia_sheet_1.png && "
        "docker cp /tmp/encyclopedia_sheet_2.png api-dev:/tmp/encyclopedia_sheet_2.png && "
        "docker cp /tmp/encyclopedia_sheet_3.png api-dev:/tmp/encyclopedia_sheet_3.png && "
        "docker cp /tmp/encyclopedia_sheet_4.png api-dev:/tmp/encyclopedia_sheet_4.png && "
        "docker cp /tmp/_replace_encyclopedia_sheets_png.py api-dev:/tmp/_replace_encyclopedia_sheets_png.py && "
        "docker exec -w /app -e PYTHONPATH=/app/package api-dev python /tmp/_replace_encyclopedia_sheets_png.py",
        timeout=90,
    )
    print(stdout.read().decode("utf-8", "replace"))
    err = stderr.read().decode("utf-8", "replace")
    if err.strip():
        print(err[-800:])
    client.close()


if __name__ == "__main__":
    main()
