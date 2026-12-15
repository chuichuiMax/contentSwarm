#!/usr/bin/env python3
"""Set employee.role from spreadsheet role column; ensure content_roles exist."""
from __future__ import annotations

import asyncio
import json
import uuid

from sqlalchemy import select

from yuxi.repositories.role_repository import RoleRepository
from yuxi.services.employee_service import EmployeeUpdate, update_employee
from yuxi.services.role_service import next_role_code
from yuxi.repositories.employee_repository import EmployeeRepository
from yuxi.storage.postgres.manager import pg_manager
from yuxi.storage.postgres.models_business import User

UPDATES = [
    {"phone": "13787314895", "role": "总经理"},
    {"phone": "15073130933", "role": "产品经理"},
    {"phone": "13873129681", "role": "品牌营销总监"},
    {"phone": "13907332840", "role": "店面总经理"},
    {"phone": "18975868932", "role": "经理"},
    {"phone": "17608496120", "role": "主管"},
    {"phone": "17788951116", "role": "总监"},
    {"phone": "18229774531", "role": "店面总经理"},
]


async def ensure_role(session, admin_uid: str, name: str) -> None:
    repo = RoleRepository(session)
    if await repo.get_by_code_or_name(name):
        return
    code = next_role_code(await repo.list_codes())
    await repo.create(
        {
            "id": str(uuid.uuid4()),
            "role_code": code,
            "name": name,
            "role_type": "新增",
            "enabled": True,
            "permissions": [],
            "created_by": admin_uid,
        }
    )
    await session.flush()


async def main() -> int:
    results = []
    async with pg_manager.get_async_session_context() as session:
        admin = (
            await session.execute(
                select(User).where(User.role == "superadmin", User.is_deleted == 0).limit(1)
            )
        ).scalar_one()
        admin_uid = str(admin.uid)
        role_names = {u["role"] for u in UPDATES}
        for role_name in sorted(role_names):
            await ensure_role(session, admin_uid, role_name)
        await session.commit()

        repo = EmployeeRepository(session)
        for row in UPDATES:
            employee = await repo.get_by_login_account(row["phone"])
            if employee is None:
                results.append({**row, "status": "not_found"})
                continue
            updated = await update_employee(
                session,
                employee.id,
                EmployeeUpdate(role=row["role"], current_department=""),
            )
            await session.commit()
            emp = updated["employee"]
            results.append(
                {
                    "name": emp["name"],
                    "phone": row["phone"],
                    "role": emp["role"],
                    "status": "ok",
                }
            )
    print(json.dumps({"results": results}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))