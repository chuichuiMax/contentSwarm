#!/usr/bin/env python3
import os
import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
body = r'''
import json
from pathlib import Path
from yuxi.services.fang_housedetail_sync import estate_update_from_housedetail, has_housedetail_content

detail_dir = Path("/tmp/hunan-loupan-data/housedetail_by_city")
files = sorted(p for p in detail_dir.glob("*.json") if not p.name.startswith("_"))
print("city_files", len(files))
total = 0
ok = 0
for fp in files:
    rows = json.loads(fp.read_text(encoding="utf-8"))
    if not isinstance(rows, list):
        print("not_list", fp.name, type(rows))
        continue
    total += len(rows)
    for row in rows[:3]:
        if estate_update_from_housedetail(row):
            ok += 1
print("rows_total", total)
sample = json.loads(files[0].read_text(encoding="utf-8"))[0] if files else {}
print("sample_keys", sorted(sample.keys())[:25])
print("has_content_first", has_housedetail_content(sample) if sample else None)
with_content = 0
for fp in files:
    for row in json.loads(fp.read_text(encoding="utf-8")):
        if has_housedetail_content(row):
            with_content += 1
named = sum(
    1
    for fp in files
    for row in json.loads(fp.read_text(encoding="utf-8"))
    if str(row.get("楼盘名称") or "").strip()
)
print("with_housedetail_content", with_content)
print("with_loupan_name", named)
for fp in files:
    for row in json.loads(fp.read_text(encoding="utf-8")):
        if has_housedetail_content(row):
            print("example", row.get("楼盘名称"), row.get("开发商"), row.get("楼盘地址")[:40] if row.get("楼盘地址") else "")
            break
    else:
        continue
    break
'''

c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(HOST, username="root", password=PASSWORD, timeout=20)
sftp = c.open_sftp()
with sftp.open("/tmp/_probe_import.py", "w") as f:
    f.write(body)
sftp.close()
_, o, e = c.exec_command(
    "docker cp /tmp/_probe_import.py api-dev:/tmp/_probe_import.py && docker exec -w /app api-dev python /tmp/_probe_import.py",
    timeout=120,
)
print(o.read().decode("utf-8", "replace"))
print(e.read().decode("utf-8", "replace"))
c.close()