#!/usr/bin/env python3
"""Upload 中铁·岭南府 floor plans and deploy the unit list."""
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
FILE_ID = "fede4cb1-ca9f-4fe1-88cf-fd926f667e9f"
ASSETS = Path(r"C:\Users\10533\.cursor\projects\c-hirunAI-cowxiao-contentSwarm\assets")
SOURCES = {
    1: ASSETS / "c__Users_10533_AppData_Roaming_Cursor_User_workspaceStorage_4a2de301de40361909aa779f4e023bab_images_748x600__1_-41abbf81-9f17-4964-a6b4-25f052915672.png",
    2: ASSETS / "c__Users_10533_AppData_Roaming_Cursor_User_workspaceStorage_4a2de301de40361909aa779f4e023bab_images_200x150-6001ba49-575c-4b32-aac7-c671b11adab6.png",
    3: ASSETS / "c__Users_10533_AppData_Roaming_Cursor_User_workspaceStorage_4a2de301de40361909aa779f4e023bab_images_748x600__6_-ba49bd17-296c-47eb-b426-a309be6565d0.png",
    4: ASSETS / "c__Users_10533_AppData_Roaming_Cursor_User_workspaceStorage_4a2de301de40361909aa779f4e023bab_images_748x600__5_-e7c34426-74df-4d2c-a040-af4dee541b18.png",
    5: ASSETS / "c__Users_10533_AppData_Roaming_Cursor_User_workspaceStorage_4a2de301de40361909aa779f4e023bab_images_748x600__4_-c4608d20-377e-4dc2-af35-8d22125269be.png",
    6: ASSETS / "c__Users_10533_AppData_Roaming_Cursor_User_workspaceStorage_4a2de301de40361909aa779f4e023bab_images_748x600__7_-6d86ca40-cefa-4ac1-a838-ff51e34de44e.png",
}
ROOT = Path(r"c:\hirunAI\cowxiao\contentSwarm")
FRONT = {
    ROOT / "web/src/data/adminPlatformSeed.js": "/srv/contentswarm/web/src/data/adminPlatformSeed.js",
    ROOT / "web/src/utils/adminPlatformStore.js": "/srv/contentswarm/web/src/utils/adminPlatformStore.js",
    ROOT / "web/src/views/admin/BuildingDetailView.vue": "/srv/contentswarm/web/src/views/admin/BuildingDetailView.vue",
}
SCRIPT = textwrap.dedent(
    f"""
    import asyncio
    from pathlib import Path
    from yuxi.storage.minio.client import get_minio_client

    FILE_ID = "{FILE_ID}"

    async def main():
        client = get_minio_client()
        for index in range(1, 7):
            data = Path(f"/tmp/unit_plan_{{index}}.png").read_bytes()
            object_name = f"estate-units/{{FILE_ID}}/{{index}}.png"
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
        with sftp.file(f"/tmp/unit_plan_{index}.png", "wb") as handle:
            handle.write(data)
        print("local", index, len(data), hashlib.sha256(data).hexdigest()[:12], data[:8])
    for local, remote in FRONT.items():
        sftp.put(str(local), remote)
    with sftp.file("/tmp/_upload_unit_plans.py", "w") as handle:
        handle.write(SCRIPT)
    sftp.close()
    copies = " && ".join(
        f"docker cp /tmp/unit_plan_{index}.png api-dev:/tmp/unit_plan_{index}.png" for index in range(1, 7)
    )
    _, stdout, stderr = client.exec_command(
        copies
        + " && docker cp /tmp/_upload_unit_plans.py api-dev:/tmp/_upload_unit_plans.py && "
        "docker exec -w /app -e PYTHONPATH=/app/package api-dev python /tmp/_upload_unit_plans.py",
        timeout=90,
    )
    print(stdout.read().decode("utf-8", "replace").encode("ascii", "replace").decode())
    err = stderr.read().decode("utf-8", "replace")
    if err.strip():
        print(err[-600:].encode("ascii", "replace").decode())
    client.close()


if __name__ == "__main__":
    main()
