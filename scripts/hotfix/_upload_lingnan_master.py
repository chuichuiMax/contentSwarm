#!/usr/bin/env python3
"""Upload 中铁·岭南府 master plan and deploy the album view."""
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
SOURCE = Path(
    r"C:\Users\10533\.cursor\projects\c-hirunAI-cowxiao-contentSwarm\assets"
    r"\c__Users_10533_AppData_Roaming_Cursor_User_workspaceStorage_4a2de301de40361909aa779f4e023bab_images_1400x933-87fb3142-c547-41f8-a4ba-1464ce555526.png"
)
ROOT = Path(r"c:\hirunAI\cowxiao\contentSwarm")
FRONT = {
    ROOT / "web/src/data/adminPlatformSeed.js": "/srv/contentswarm/web/src/data/adminPlatformSeed.js",
    ROOT / "web/src/views/admin/BuildingDetailView.vue": "/srv/contentswarm/web/src/views/admin/BuildingDetailView.vue",
}
SCRIPT = textwrap.dedent(
    f"""
    import asyncio
    from pathlib import Path
    from yuxi.storage.minio.client import get_minio_client

    FILE_ID = "{FILE_ID}"

    async def main():
        data = Path("/tmp/lingnan_master.png").read_bytes()
        object_name = f"estate-units/{{FILE_ID}}/master.png"
        client = get_minio_client()
        await client.aupload_file("public", object_name, data, content_type="image/png")
        print(len(data), data[:8])

    asyncio.run(main())
    """
)


def png_bytes(path: Path) -> bytes:
    image = Image.open(path).convert("RGB")
    buffer = io.BytesIO()
    image.save(buffer, format="PNG", optimize=True)
    return buffer.getvalue()


def main() -> None:
    data = png_bytes(SOURCE)
    print("local", len(data), hashlib.sha256(data).hexdigest()[:12], data[:8])
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(HOST, username="root", password=PASSWORD, timeout=20)
    sftp = client.open_sftp()
    with sftp.file("/tmp/lingnan_master.png", "wb") as handle:
        handle.write(data)
    for local, remote in FRONT.items():
        sftp.put(str(local), remote)
    with sftp.file("/tmp/_upload_lingnan_master.py", "w") as handle:
        handle.write(SCRIPT)
    sftp.close()
    _, stdout, stderr = client.exec_command(
        "docker cp /tmp/lingnan_master.png api-dev:/tmp/lingnan_master.png && "
        "docker cp /tmp/_upload_lingnan_master.py api-dev:/tmp/_upload_lingnan_master.py && "
        "docker exec -w /app -e PYTHONPATH=/app/package api-dev python /tmp/_upload_lingnan_master.py",
        timeout=90,
    )
    print(stdout.read().decode("utf-8", "replace").encode("ascii", "replace").decode())
    err = stderr.read().decode("utf-8", "replace")
    if err.strip():
        print(err[-600:].encode("ascii", "replace").decode())
    client.close()


if __name__ == "__main__":
    main()
