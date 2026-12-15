#!/usr/bin/env python3
"""Bulk add content employees with mini-program (app) login on production."""
from __future__ import annotations

import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import paramiko

HOST = os.environ.get("SSL_DEPLOY_HOST", "172.16.103.17")
PASSWORD = os.environ.get("DEPLOY_SSH_PASSWORD", "Hirun2026@")
API = "http://127.0.0.1:5050"

NEW_EMPLOYEES = [
    {"name": "李艳", "title": "总经理", "phone": "13787314895"},
    {"name": "王银", "title": "产品经理", "phone": "15073130933"},
    {"name": "王青", "title": "品牌营销总监", "phone": "13873129681"},
    {"name": "肖馗立", "title": "店面总经理", "phone": "13907332840"},
    {"name": "汤新疆", "title": "经理", "phone": "18975868932"},
    {"name": "庾涵", "title": "主管", "phone": "17608496120"},
    {"name": "李雪姣", "title": "总监", "phone": "17788951116"},
    {"name": "黄俊", "title": "店面总经理", "phone": "18229774531"},
]

# Content role name on platform (must exist in content_roles).
DEFAULT_ROLE = "运营"

REMOTE_PY = r'''
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

API = "http://127.0.0.1:5050"
NEW_EMPLOYEES = json.loads(sys.argv[1])
DEFAULT_ROLE = sys.argv[2]

def env_get(key):
    path = "/opt/contentSwarm/.env"
    if not os.path.isfile(path):
        return ""
    for line in open(path, encoding="utf-8", errors="replace"):
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        if k.strip() == key:
            v = v.strip().strip('"').strip("'")
            return v
    return ""

def api(method, path, token=None, data=None):
    headers = {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    body = None
    if data is not None:
        body = json.dumps(data).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(f"{API}{path}", data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return resp.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            payload = {"raw": raw[:500]}
        return exc.code, payload

user = env_get("YUXI_SUPER_ADMIN_NAME") or "admin"
pwd = env_get("YUXI_SUPER_ADMIN_PASSWORD")
if not pwd:
    raise SystemExit("missing YUXI_SUPER_ADMIN_PASSWORD")

req = urllib.request.Request(
    f"{API}/api/auth/token",
    data=urllib.parse.urlencode({"username": user, "password": pwd}).encode(),
    headers={"Content-Type": "application/x-www-form-urlencoded"},
    method="POST",
)
with urllib.request.urlopen(req, timeout=30) as resp:
    token = json.loads(resp.read().decode()).get("access_token")
if not token:
    raise SystemExit("login failed")

_, roles_body = api("GET", "/api/roles", token=token)
role_names = {r.get("name") for r in (roles_body.get("roles") or [])}
role = DEFAULT_ROLE if DEFAULT_ROLE in role_names else (sorted(role_names)[0] if role_names else DEFAULT_ROLE)

_, listing = api("GET", "/api/employees", token=token)
employees = listing.get("employees") or []
by_phone = {str(e.get("login_account") or "").strip(): e for e in employees}
existing_phones = set(by_phone)
existing_codes = {
    str(e.get("employee_code") or "").strip().upper()
    for e in (listing.get("employees") or [])
}
max_h = 0
for code in existing_codes:
    m = re.fullmatch(r"H(\d+)", code, re.I)
    if m:
        max_h = max(max_h, int(m.group(1)))

results = []
for row in NEW_EMPLOYEES:
    phone = row["phone"].strip()
    name = row["name"].strip()
    title = row.get("title") or ""
    if phone in existing_phones:
        emp = by_phone[phone]
        ports = list(emp.get("login_port") or [])
        if "app" not in ports:
            ports.append("app")
            ports = [p for p in ("pc", "app") if p in ports]
            pk = str(emp.get("id") or "")
            if pk.startswith("user:"):
                results.append({"name": name, "phone": phone, "status": "skipped_user_row"})
                continue
            status, body = api("PATCH", f"/api/employees/{pk}", token=token, data={"login_port": ports})
            results.append(
                {
                    "name": name,
                    "phone": phone,
                    "status": "updated_app" if status == 200 else "update_failed",
                    "employee_code": emp.get("employee_code"),
                    "http": status,
                    "body": body if status != 200 else None,
                }
            )
        else:
            results.append(
                {
                    "name": name,
                    "phone": phone,
                    "status": "skipped_has_app",
                    "employee_code": emp.get("employee_code"),
                }
            )
        continue
    max_h += 1
    code = f"H{max_h:05d}"
    while code.upper() in existing_codes:
        max_h += 1
        code = f"H{max_h:05d}"
    payload = {
        "employee_code": code,
        "name": name,
        "login_account": phone,
        "current_branch": "",
        "current_department": title,
        "gender": "female" if name in {"李艳", "王青", "李雪姣"} else "male",
        "login_port": ["app"],
        "role": role,
        "enabled": True,
    }
    status, body = api("POST", "/api/employees", token=token, data=payload)
    if status == 200:
        emp = body.get("employee") or {}
        results.append(
            {
                "name": name,
                "phone": phone,
                "status": "created",
                "employee_code": emp.get("employee_code"),
                "id": emp.get("id"),
                "login_port": emp.get("login_port"),
                "role": emp.get("role"),
            }
        )
        existing_phones.add(phone)
        existing_codes.add(code.upper())
    else:
        results.append({"name": name, "phone": phone, "status": "error", "http": status, "body": body})

print(json.dumps({"role_used": role, "results": results}, ensure_ascii=False, indent=2))
'''


def main() -> int:
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(HOST, username="root", password=PASSWORD, timeout=25)
    try:
        sftp = client.open_sftp()
        remote_path = "/tmp/_bulk_add_mp_employees.py"
        with sftp.file(remote_path, "w") as handle:
            handle.write(REMOTE_PY)
        sftp.close()
        employees_json = json.dumps(NEW_EMPLOYEES, ensure_ascii=False)
        cmd = f"python3 {remote_path} {json.dumps(employees_json)} {DEFAULT_ROLE}"
        stdin, stdout, stderr = client.exec_command(cmd, timeout=180)
        out = stdout.read().decode("utf-8", errors="replace")
        err = stderr.read().decode("utf-8", errors="replace")
        print(out)
        if err.strip():
            print(err, file=sys.stderr)
        out_path = Path(__file__).with_suffix(".out.txt")
        out_path.write_text(out + ("\n" + err if err else ""), encoding="utf-8")
        return 0 if '"status": "error"' not in out else 1
    finally:
        client.close()


if __name__ == "__main__":
    raise SystemExit(main())