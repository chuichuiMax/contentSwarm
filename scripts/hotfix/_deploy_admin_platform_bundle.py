#!/usr/bin/env python3
"""Hotfix: PC/小程序管理平台 bundle 同步（动态、方案、扫楼、相册元数据）。

上传文件到测试机 /srv/contentswarm，并 docker cp 进 api-dev，重启 API 后探测路由：

  GET  /api/mp/admin-platform/bundle           （小程序，需 JWT → 401 即表示已挂载）
  GET  /api/estate-buildings/admin-platform/bundle
  PUT  /api/estate-buildings/admin-platform/bundle

用法（本机）::

  set DEPLOY_SSH_PASSWORD=...   # 可选，默认同仓库其它 hotfix
  python scripts/hotfix/_deploy_admin_platform_bundle.py

公网探测: http://124.232.148.28:8080
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
PUBLIC_BASE = os.environ.get("DEPLOY_PUBLIC_BASE", "http://124.232.148.28:8080")
REPO = Path(__file__).resolve().parents[2]

FILES = [
    "backend/package/yuxi/services/admin_platform_bundle_service.py",
    "backend/package/yuxi/storage/postgres/models_content.py",
    "backend/server/routers/mp_router.py",
    "backend/server/routers/estate_building_router.py",
]

VERIFY_SCRIPT = r"""
import asyncio
from yuxi.services.admin_platform_bundle_service import (
    ensure_admin_platform_bundle_table,
    get_admin_platform_bundle,
    put_admin_platform_bundle,
)
from yuxi.storage.postgres.manager import pg_manager


async def main():
    pg_manager.initialize()
    async with pg_manager.get_async_session_context() as db:
        await ensure_admin_platform_bundle_table(db)
        empty = await get_admin_platform_bundle(db)
        await put_admin_platform_bundle(db, {"plans": [], "_probe": True}, updated_by="hotfix")
        saved = await get_admin_platform_bundle(db)
    print("empty_keys", sorted(empty.get("bundle", {}).keys()))
    print("probe", saved.get("bundle", {}).get("_probe"), saved.get("updatedAt"))


asyncio.run(main())
"""


def run(client: paramiko.SSHClient, cmd: str, timeout: int = 180) -> str:
    chan = client.get_transport().open_session()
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
    else:
        chan.close()
        raise TimeoutError(cmd[:160])
    return b"".join(chunks).decode("utf-8", "replace")


def http_status(url: str) -> int:
    try:
        with urllib.request.urlopen(url, timeout=25) as response:
            return response.status
    except urllib.error.HTTPError as exc:
        return exc.code


def main() -> int:
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(HOST, username="root", password=PASSWORD, timeout=20)
    lines: list[str] = []
    try:
        sftp = client.open_sftp()
        for rel in FILES:
            local = REPO / rel
            if not local.is_file():
                raise FileNotFoundError(local)
            remote = f"/srv/contentswarm/{rel.replace(chr(92), '/')}"
            remote_dir = str(Path(remote).parent).replace("\\", "/")
            run(client, f"mkdir -p '{remote_dir}'", timeout=20)
            sftp.put(str(local), remote)
            container_path = "/app/" + rel[len("backend/") :].replace("\\", "/")
            for container in ("api-dev", "worker-dev"):
                run(client, f"docker cp '{remote}' {container}:{container_path}", timeout=45)
            lines.append(f"PUT {rel}")
        with sftp.file("/tmp/_verify_admin_platform_bundle.py", "w") as handle:
            handle.write(VERIFY_SCRIPT.strip() + "\n")
        sftp.close()

        lines.append(run(client, "cd /srv/contentswarm && docker compose --env-file .env restart api", timeout=120))
        health_ok = False
        for i in range(30):
            code = run(
                client,
                "curl -sS -m 5 -o /dev/null -w '%{http_code}' http://127.0.0.1:5050/api/system/health || true",
                timeout=20,
            ).strip()
            lines.append(f"health[{i}]={code}")
            if code == "200":
                health_ok = True
                break
            time.sleep(2)
        if not health_ok:
            lines.append(run(client, "docker logs api-dev --tail 40", timeout=30))
            print("\n".join(lines))
            return 1

        lines.append(
            run(
                client,
                "docker cp /tmp/_verify_admin_platform_bundle.py api-dev:/tmp/_verify_admin_platform_bundle.py && "
                "docker exec -w /app -e PYTHONPATH=/app/package api-dev python /tmp/_verify_admin_platform_bundle.py",
                timeout=90,
            )
        )

        spec = json.loads(
            urllib.request.urlopen(f"{PUBLIC_BASE}/openapi.json", timeout=30).read().decode("utf-8", "replace")
        )
        paths = spec.get("paths", {})
        mp_path = "/api/mp/admin-platform/bundle"
        pc_get = "/api/estate-buildings/admin-platform/bundle"
        pc_put = "/api/estate-buildings/admin-platform/bundle"
        openapi_ok = mp_path in paths and pc_get in paths and pc_put in paths
        mp_code = http_status(f"{PUBLIC_BASE}{mp_path}")
        pc_get_code = http_status(f"{PUBLIC_BASE}{pc_get}")

        summary = {
            "openapi": openapi_ok,
            "mp_bundle_status": mp_code,
            "pc_bundle_get_status": pc_get_code,
            "public_base": PUBLIC_BASE,
        }
        lines.append("SUMMARY " + json.dumps(summary, ensure_ascii=False))
        print("\n".join(lines))
        # 401 = 路由存在且需登录；200 = 已带 cookie 或将来放开
        route_live = mp_code in (200, 401) and pc_get_code in (200, 401)
        return 0 if openapi_ok and route_live else 1
    finally:
        client.close()


if __name__ == "__main__":
    raise SystemExit(main())