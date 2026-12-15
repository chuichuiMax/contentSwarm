#!/usr/bin/env python3
import os
import paramiko

HOST = "172.16.103.15"
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
URL = "http://127.0.0.1:8080/public/estate-units/fede4cb1-ca9f-4fe1-88cf-fd926f667e9f/master.png"
VUE = "http://127.0.0.1:8080/src/views/admin/BuildingDetailView.vue"

client = paramiko.SSHClient()
client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
client.connect(HOST, username="root", password=PASSWORD, timeout=20)
_, stdout, stderr = client.exec_command(
    f"curl -sS -D - -o /tmp/lingnan_master_check.png {URL} | head -n 12; "
    "python3 -c \"p=open('/tmp/lingnan_master_check.png','rb'); d=p.read(8); import os; "
    "print('bytes', os.path.getsize('/tmp/lingnan_master_check.png'), d)\"; "
    f"curl -sS -o /tmp/building_detail.vue {VUE}; "
    "grep -c master-photo /tmp/building_detail.vue",
    timeout=40,
)
print(stdout.read().decode("utf-8", "replace").encode("ascii", "replace").decode())
err = stderr.read().decode("utf-8", "replace")
if err.strip():
    print(err[-400:].encode("ascii", "replace").decode())
client.close()
