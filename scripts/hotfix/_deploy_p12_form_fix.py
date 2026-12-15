#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import time
from pathlib import Path

import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
REPO = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().with_suffix(".out.txt")

FILES = [
    (
        REPO / "backend/package/yuxi/content_cover/ai_cover_prompt.py",
        "/srv/contentswarm/backend/package/yuxi/content_cover/ai_cover_prompt.py",
        "/app/package/yuxi/content_cover/ai_cover_prompt.py",
    ),
    (
        REPO / "backend/package/yuxi/services/content_direct_worker.py",
        "/srv/contentswarm/backend/package/yuxi/services/content_direct_worker.py",
        "/app/package/yuxi/services/content_direct_worker.py",
    ),
    (
        REPO / "backend/test/unit/content/test_ai_cover_prompt_materialize.py",
        "/srv/contentswarm/backend/test/unit/content/test_ai_cover_prompt_materialize.py",
        "/app/test/unit/content/test_ai_cover_prompt_materialize.py",
    ),
    (
        REPO / "backend/test/unit/content/test_cover_generation.py",
        "/srv/contentswarm/backend/test/unit/content/test_cover_generation.py",
        "/app/test/unit/content/test_cover_generation.py",
    ),
]

CHECK = r'''
import json
from yuxi.content_cover.ai_cover_prompt import (
    AI_COVER_CATALOG_SAMPLE_P12_FORM,
    ai_cover_prompt_body_for_catalog,
    build_site_header_lines,
    materialize_ai_cover_prompt,
    normalize_cover_form_values,
)

# reproduce ct_d4f25646 shape
user_request = json.dumps(
    {
        "contentType": {"typeName": "装修案例分享", "contentTypeCode": "CT01"},
        "businessVariables": {
            "外框面积": "145",
            "楼盘信息": "桃李九章",
            "设计风格": "雅致现代",
            "所在区域": "芙蓉区",
        },
    },
    ensure_ascii=False,
)
merged = normalize_cover_form_values(
    {
        "user_request": user_request,
        "business_variables": {"user_request": user_request},
    }
)
assert merged["楼盘信息"] == "桃李九章"
assert merged["外框面积"] == "145"
line1, line2 = build_site_header_lines(title="营销", subtitle="副", form_values=merged)
assert line1 == "桃李九章", line1
assert line2 == "145㎡雅致现代实景", line2

catalog = ai_cover_prompt_body_for_catalog("p12")
assert AI_COVER_CATALOG_SAMPLE_P12_FORM["工地地址"] in catalog
live = materialize_ai_cover_prompt(
    catalog,
    title="回到家窝进这张椅子",
    subtitle="桃李九章145㎡雅致现代",
    form_values=merged,
)
assert "中建钰山湖" not in live
assert "245㎡意式轻奢实景" not in live
assert "第一行：桃李九章" in live
assert "第二行：145㎡雅致现代实景" in live
print("OK_P12_FORM")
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
    lines = []
    try:
        sftp = c.open_sftp()
        for local, _, _ in FILES:
            sftp.put(str(local), f"/tmp/{local.name}")
            lines.append(f"PUT {local.name}")
        with sftp.file("/tmp/_check_p12_form.py", "w") as f:
            f.write(CHECK)
        sftp.close()

        for local, host_path, container_path in FILES:
            remote_tmp = f"/tmp/{local.name}"
            for container in ("api-dev", "worker-dev"):
                run(
                    c,
                    f"cp {remote_tmp} {host_path} && docker cp {remote_tmp} {container}:{container_path}",
                    timeout=60,
                )
                lines.append(f"SYNC {container}:{container_path}")

        # worker has no hot reload
        lines.append(run(c, "docker restart worker-dev", timeout=90))
        time.sleep(6)
        check = run(
            c,
            "docker cp /tmp/_check_p12_form.py api-dev:/tmp/_check_p12_form.py && "
            "timeout 60 docker exec -w /app api-dev python /tmp/_check_p12_form.py",
            timeout=90,
        )
        lines.append(check)
        worker_check = run(
            c,
            "timeout 60 docker exec -w /app worker-dev python /tmp/_check_p12_form.py 2>&1 || "
            "(docker cp /tmp/_check_p12_form.py worker-dev:/tmp/_check_p12_form.py && "
            "timeout 60 docker exec -w /app worker-dev python /tmp/_check_p12_form.py)",
            timeout=90,
        )
        lines.append(worker_check)
        text = "\n".join(lines)
        OUT.write_text(text, encoding="utf-8")
        print(text.encode("ascii", "replace").decode("ascii")[-4000:])
        return 0 if "OK_P12_FORM" in check and "OK_P12_FORM" in worker_check else 1
    finally:
        c.close()


if __name__ == "__main__":
    raise SystemExit(main())
