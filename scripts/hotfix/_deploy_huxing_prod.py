#!/usr/bin/env python3
"""Upload hunan-loupan.json + huxing_images (non-deleted) to prod and run huxing-db."""
from __future__ import annotations

import json
import os
import tarfile
import tempfile
from pathlib import Path

import paramiko

HOST = os.environ.get("SSL_DEPLOY_HOST", "172.16.103.17")
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD", "Hirun2026@")
DATA_ROOT = Path(os.environ.get("LOUPAN_DATA_ROOT", r"C:\Users\10533\Desktop\楼盘"))


def active_loupan_ids(loupan_path: Path) -> dict[str, str]:
    rows = json.loads(loupan_path.read_text(encoding="utf-8"))
    out: dict[str, str] = {}
    for row in rows:
        if row.get("deleted"):
            continue
        lid = str(row.get("id") or "").strip()
        if lid:
            out[lid] = str(row.get("city") or "未知")
    return out


def build_tar(loupan_path: Path, huxing_root: Path, tar_path: Path) -> dict:
    active = active_loupan_ids(loupan_path)
    stats = {"active_loupan": len(active), "dirs": 0, "files": 0}
    with tarfile.open(tar_path, "w:gz") as tar:
        tar.add(loupan_path, arcname="loupan-data/hunan-loupan.json")
        for lid, city in active.items():
            img_dir = huxing_root / city / lid
            if not img_dir.is_dir():
                continue
            stats["dirs"] += 1
            for path in img_dir.rglob("*"):
                if path.is_file():
                    stats["files"] += 1
                    rel = f"loupan-data/huxing_images/{city}/{lid}/{path.relative_to(img_dir).as_posix()}"
                    tar.add(path, arcname=rel)
    return stats


def run_ssh(client: paramiko.SSHClient, cmd: str, timeout: int = 3600) -> str:
    _, stdout, stderr = client.exec_command(cmd, timeout=timeout)
    out = stdout.read().decode("utf-8", errors="replace")
    err = stderr.read().decode("utf-8", errors="replace")
    code = stdout.channel.recv_exit_status()
    if code != 0:
        raise RuntimeError(f"exit {code}: {cmd}\n{out}\n{err}")
    return out + err


def main() -> int:
    loupan_path = DATA_ROOT / "hunan-loupan.json"
    huxing_root = DATA_ROOT / "huxing_images"
    if not loupan_path.is_file() or not huxing_root.is_dir():
        raise SystemExit(f"missing data under {DATA_ROOT}")

    with tempfile.NamedTemporaryFile(suffix=".tar.gz", delete=False) as tmp:
        tar_path = Path(tmp.name)
    pack_stats = build_tar(loupan_path, huxing_root, tar_path)
    print("pack", pack_stats, "tar_mb", round(tar_path.stat().st_size / 1024 / 1024, 1))

    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(HOST, username="root", password=PASSWORD, timeout=30)
    try:
        remote_tar = "/tmp/loupan-huxing-import.tar.gz"
        sftp = client.open_sftp()
        sftp.put(str(tar_path), remote_tar)
        sftp.close()
        tar_path.unlink(missing_ok=True)

        run_ssh(client, "rm -rf /tmp/loupan-data && mkdir -p /tmp/loupan-data")
        run_ssh(client, f"tar -xzf {remote_tar} -C /tmp")
        run_ssh(client, "docker exec api-dev rm -rf /tmp/loupan-data")
        run_ssh(
            client,
            "docker cp /tmp/loupan-data api-dev:/tmp/loupan-data",
            timeout=3600,
        )

        pipeline = Path(__file__).resolve().parents[2] / "backend" / "scripts" / "hunan_fang_loupan_pipeline.py"
        sftp = client.open_sftp()
        sftp.put(str(pipeline), "/tmp/hunan_fang_loupan_pipeline.py")
        sftp.close()
        run_ssh(client, "docker cp /tmp/hunan_fang_loupan_pipeline.py api-dev:/app/scripts/hunan_fang_loupan_pipeline.py")

        # Ensure /public/ nginx snippet exists (same as PM cert deploy)
        snippet_check = run_ssh(
            client,
            "grep -c minio-public-proxy /etc/nginx/sites-enabled/ai.hi-run.net || true",
        ).strip()
        if snippet_check == "0":
            minio_ip = run_ssh(
                client,
                "docker inspect minio --format '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}'",
            ).strip()
            snippet = f"""# minio-public-proxy
location ^~ /public/ {{
    proxy_pass http://{minio_ip}:9000/public/;
    proxy_http_version 1.1;
    proxy_set_header Host $host;
    proxy_set_header Connection "";
    proxy_buffering off;
}}
"""
            run_ssh(
                client,
                f"cat > /etc/nginx/snippets/minio-public-proxy.conf <<'EOF'\n{snippet}EOF",
            )
            run_ssh(
                client,
                "sed -i '/location \\/api\\//i\\    include /etc/nginx/snippets/minio-public-proxy.conf;\\n' /etc/nginx/sites-enabled/ai.hi-run.net",
            )
            run_ssh(client, "nginx -t && systemctl reload nginx")

        out = run_ssh(
            client,
            "docker exec -w /app api-dev python scripts/hunan_fang_loupan_pipeline.py "
            "--data-root /tmp/loupan-data --steps huxing-db",
            timeout=3600,
        )
        print(out)
        Path(__file__).with_suffix(".out.txt").write_text(out, encoding="utf-8")
    finally:
        client.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())