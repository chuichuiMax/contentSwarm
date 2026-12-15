#!/usr/bin/env python3
"""Add employees with app port via ORM (runs in api-dev container)."""
from __future__ import annotations

import asyncio
import json
import re
import sys
import uuid

from sqlalchemy import select

from yuxi.repositories.employee_repository import EmployeeRepository
from yuxi.repositories.role_repository import RoleRepository
from yuxi.services.employee_service import EmployeeCreate, create_employee, update_employee, EmployeeUpdate
from yuxi.services.role_service import next_role_code
from yuxi.storage.postgres.manager import pg_manager
from yuxi.storage.postgres.models_business import User
from yuxi.storage.postgres.models_content import ContentEmployee

NEW_EMPLOYEES = [
    {"name": "李艳", "role": "总经理", "phone": "13787314895", "gender": "female"},
    {"name": "王银", "role": "产品经理", "phone": "15073130933", "gender": "male"},
    {"name": "王青", "role": "品牌营销总监", "phone": "13873129681", "gender": "female"},
    {"name": "肖馗立", "role": "店面总经理", "phone": "13907332840", "gender": "male"},
    {"name": "汤新疆", "role": "经理", "phone": "18975868932", "gender": "male"},
    {"name": "庾涵", "role": "主管", "phone": "17608496120", "gender": "female"},
    {"name": "李雪姣", "role": "总监", "phone": "17788951116", "gender": "female"},
    {"name": "黄俊", "role": "店面总经理", "phone": "18229774531", "gender": "male"},
]


async def _admin_user(session) -> User:
    row = await session.execute(
        select(User).where(User.role == "superadmin", User.is_deleted == 0).order_by(User.id.asc()).limit(1)
    )
    user = row.scalar_one_or_none()
    if user is None:
        raise RuntimeError("no superadmin user")
    return user


def _next_code(codes: set[str]) -> str:
    max_h = 0
    for code in codes:
        m = re.fullmatch(r"H(\d{5})", code, re.I)
        if m:
            max_h = max(max_h, int(m.group(1)))
    return f"H{max_h + 1:05d}"


async def _ensure_role(session, admin_uid: str, name: str) -> None:
    repo = RoleRepository(session)
    if await repo.get_by_code_or_name(name):
        return
    await repo.create(
        {
            "id": str(uuid.uuid4()),
            "role_code": next_role_code(await repo.list_codes()),
            "name": name,
            "role_type": "新增",
            "enabled": True,
            "permissions": [],
            "created_by": admin_uid,
        }
    )
    await session.flush()


async def main() -> int:
    results: list[dict] = []
    async with pg_manager.get_async_session_context() as session:
        admin = await _admin_user(session)
        admin_uid = str(admin.uid)
        for role_name in {row["role"] for row in NEW_EMPLOYEES}:
            await _ensure_role(session, admin_uid, role_name)
        await session.commit()
        repo = EmployeeRepository(session)
        codes = {e.employee_code.upper() for e in await repo.list_employees()}
        for row in NEW_EMPLOYEES:
            phone = row["phone"].strip()
            existing = await repo.get_by_login_account(phone)
            if existing is not None:
                ports = list(existing.login_port or [])
                if "app" not in ports:
                    ports = [p for p in ("pc", "app") if p in {*ports, "app"}]
                    await update_employee(session, existing.id, EmployeeUpdate(login_port=ports))
                    await session.commit()
                    results.append(
                        {
                            "name": row["name"],
                            "phone": phone,
                            "status": "updated_app",
                            "employee_code": existing.employee_code,
                        }
                    )
                else:
                    results.append(
                        {
                            "name": row["name"],
                            "phone": phone,
                            "status": "skipped_has_app",
                            "employee_code": existing.employee_code,
                        }
                    )
                continue
            code = _next_code(codes)
            while code.upper() in codes:
                code = _next_code(codes | {code})
            payload = EmployeeCreate(
                employee_code=code,
                name=row["name"],
                login_account=phone,
                current_branch="",
                current_department="",
                gender=row["gender"],
                login_port=["app"],
                role=row["role"],
                enabled=True,
            )
            try:
                created = await create_employee(session, admin, payload)
                await session.commit()
                emp = created["employee"]
                codes.add(emp["employee_code"].upper())
                results.append(
                    {
                        "name": row["name"],
                        "phone": phone,
                        "status": "created",
                        "employee_code": emp["employee_code"],
                        "id": emp["id"],
                        "login_port": emp["login_port"],
                        "role": emp["role"],
                    }
                )
            except Exception as exc:
                await session.rollback()
                results.append({"name": row["name"], "phone": phone, "status": "error", "error": str(exc)[:300]})
    print(json.dumps({"results": results}, ensure_ascii=False, indent=2))
    return 0 if all(r.get("status") != "error" for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))