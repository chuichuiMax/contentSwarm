#!/usr/bin/env python3
"""Upload PM certificate images to prod, import to employees, fix nginx /public/ proxy."""
from __future__ import annotations

import os
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

import paramiko

HOST = os.environ.get("SSL_DEPLOY_HOST", "172.16.103.17")
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD", "Hirun2026@")
CERT_ROOT = Path(
    os.environ.get(
        "PM_CERT_DIR",
        r"C:\Users\10533\Desktop\鸿扬百科资料\鸿扬百科资料",
    )
)

SNIPPET_MARKER = "minio-public-proxy"


def find_cert_dir(root: Path) -> Path:
    candidates = list(root.rglob("*身份证已打码"))
    dirs = [p for p in candidates if p.is_dir()]
    if not dirs:
        raise FileNotFoundError(f"no cert folder under {root}")
    return max(dirs, key=lambda p: len(list(p.rglob("*.jpg"))))


def run_ssh(client: paramiko.SSHClient, cmd: str, timeout: int = 600) -> str:
    _, stdout, stderr = client.exec_command(cmd, timeout=timeout)
    out = stdout.read().decode("utf-8", errors="replace")
    err = stderr.read().decode("utf-8", errors="replace")
    code = stdout.channel.recv_exit_status()
    if code != 0:
        raise RuntimeError(f"exit {code}: {cmd}\n{out}\n{err}")
    return out + err


def main() -> int:
    cert_dir = find_cert_dir(CERT_ROOT)
    jpg_count = len(list(cert_dir.rglob("*.jpg")))
    print(f"cert_dir={cert_dir} jpg={jpg_count}")

    with tempfile.NamedTemporaryFile(suffix=".tar.gz", delete=False) as tmp:
        tar_path = Path(tmp.name)
    with tarfile.open(tar_path, "w:gz") as tar:
        tar.add(cert_dir, arcname="pm-certs")

    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(HOST, username="root", password=PASSWORD, timeout=30)
    try:
        sftp = client.open_sftp()
        remote_tar = "/tmp/pm-certs-import.tar.gz"
        sftp.put(str(tar_path), remote_tar)
        sftp.close()
        tar_path.unlink(missing_ok=True)

        run_ssh(client, "rm -rf /tmp/pm-certs && mkdir -p /tmp && tar -xzf " + remote_tar + " -C /tmp")
        cert_host_path = "/tmp/pm-certs"
        minio_ip = run_ssh(client, "docker inspect minio --format '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}'").strip()
        if not minio_ip:
            raise RuntimeError("minio ip not found")

        snippet = f"""# {SNIPPET_MARKER}
location ^~ /public/ {{
    proxy_pass http://{minio_ip}:9000/public/;
    proxy_http_version 1.1;
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_set_header Connection "";
    proxy_buffering off;
    proxy_read_timeout 120s;
}}
"""
        run_ssh(
            client,
            f"cat > /etc/nginx/snippets/{SNIPPET_MARKER}.conf <<'NGINX_EOF'\n{snippet}NGINX_EOF",
        )
        site = "/etc/nginx/sites-enabled/ai.hi-run.net"
        check = run_ssh(client, f"grep -c '{SNIPPET_MARKER}' {site} || true").strip()
        if check == "0":
            run_ssh(
                client,
                f"sed -i '/location \\/api\\//i\\    include /etc/nginx/snippets/{SNIPPET_MARKER}.conf;\\n' {site}",
            )
        run_ssh(client, "nginx -t && systemctl reload nginx")

        scp_script = Path(__file__).resolve().parents[2] / "backend" / "scripts" / "import_pm_qualification_images.py"
        if scp_script.is_file():
            sftp = client.open_sftp()
            sftp.put(str(scp_script), "/tmp/import_pm_qualification_images.py")
            sftp.close()
            run_ssh(client, "docker cp /tmp/import_pm_qualification_images.py api-dev:/app/scripts/import_pm_qualification_images.py")

        run_ssh(
            client,
            f"docker exec api-dev rm -rf /tmp/pm-certs && docker cp {cert_host_path} api-dev:/tmp/pm-certs",
            timeout=600,
        )
        out = run_ssh(
            client,
            "docker exec -w /app api-dev python scripts/import_pm_qualification_images.py --cert-dir /tmp/pm-certs",
            timeout=600,
        )
        print(out)
        out_path = Path(__file__).with_suffix(".out.txt")
        out_path.write_text(out, encoding="utf-8")
    finally:
        client.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())