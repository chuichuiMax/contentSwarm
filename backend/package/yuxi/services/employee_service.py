from __future__ import annotations

import hashlib
import io
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Any, Literal

from fastapi import HTTPException
from openpyxl import Workbook
from openpyxl.styles import Font
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from yuxi.repositories.employee_repository import EmployeeRepository
from yuxi.repositories.material_library_repository import MaterialLibraryRepository
from yuxi.services.role_service import (
    SYSTEM_ROLES,
    invalidate_role_member_count_cache,
    require_role,
    resolve_stored_user_role,
)
from yuxi.storage.postgres.models_business import Department, User
from yuxi.storage.postgres.models_content import ContentEmployee
from yuxi.utils.auth_utils import AuthUtils
from yuxi.utils.datetime_utils import SHANGHAI_TZ, format_utc_datetime, utc_now_naive

Gender = Literal["male", "female"]
LoginPort = Literal["pc", "app"]
LOGIN_PORT_ORDER: tuple[LoginPort, ...] = ("pc", "app")
DEFAULT_EMPLOYEE_PASSWORD = "123456"
SYSTEM_ROLE_LABELS = {code: name for code, name in SYSTEM_ROLES}


@dataclass(frozen=True)
class EmployeeMaterialOwner:
    user: User
    reference: str
    source: Literal["employee", "user"]
    name: str
    employee_code: str

    def to_dict(self) -> dict[str, str]:
        return {
            "id": self.reference,
            "source": self.source,
            "name": self.name,
            "employee_code": self.employee_code,
        }


class EmployeeCreate(BaseModel):
    employee_code: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=80)
    login_account: str = Field(min_length=1, max_length=64)
    current_branch: str = Field(default="", max_length=80)
    current_department: str = Field(default="", max_length=128)
    gender: Gender
    age: int | None = Field(default=None, ge=1, le=120)
    login_port: list[LoginPort] = Field(min_length=1)
    role: str = Field(min_length=1, max_length=64)
    enabled: bool = True


class EmployeeUpdate(BaseModel):
    employee_code: str | None = Field(default=None, min_length=1, max_length=64)
    name: str | None = Field(default=None, min_length=1, max_length=80)
    login_account: str | None = Field(default=None, min_length=1, max_length=64)
    current_branch: str | None = Field(default=None, max_length=80)
    current_department: str | None = Field(default=None, max_length=128)
    gender: Gender | None = None
    age: int | None = Field(default=None, ge=1, le=120)
    login_port: list[LoginPort] | None = Field(default=None, min_length=1)
    role: str | None = Field(default=None, min_length=1, max_length=64)
    enabled: bool | None = None


def _employee_error(status_code: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status_code, detail={"error": {"code": code, "message": message}})


def _normalize_login_ports(value: list[str]) -> list[str]:
    ports = [item for item in LOGIN_PORT_ORDER if item in value]
    if not ports:
        raise _employee_error(422, "EMPLOYEE_INVALID_FIELD", "请选择登录端口")
    return ports


def _normalize_text(value: str, *, field: str) -> str:
    normalized = value.strip()
    if not normalized:
        raise _employee_error(422, "EMPLOYEE_INVALID_FIELD", f"{field} 不能为空")
    return normalized


def _platform_uid(employee: ContentEmployee) -> str:
    return f"mp_{employee.id.replace('-', '')[:17]}"


def traffic_owner_uid(row: dict[str, Any]) -> str:
    if row.get("source") == "user":
        return str(row["id"]).removeprefix("user:")
    return f"mp_{str(row['id']).replace('-', '')[:17]}"


def filter_traffic_employees(
    rows: list[dict[str, Any]], *, keyword: str | None, branch: str | None, department: str | None
) -> list[dict[str, Any]]:
    text = (keyword or "").strip().casefold()
    selected_branch = (branch or "").strip()
    selected_department = (department or "").strip()
    matched = []
    for row in rows:
        if selected_branch and (row.get("current_branch") or "") != selected_branch:
            continue
        if selected_department and (row.get("current_department") or "") != selected_department:
            continue
        if text:
            haystack = " ".join(
                str(row.get(key) or "")
                for key in ("name", "login_account", "employee_code", "current_branch", "current_department")
            ).casefold()
            if text not in haystack:
                continue
        matched.append(row)
    return matched


async def resolve_employee_for_user(db: AsyncSession, user: User) -> ContentEmployee | None:
    repo = EmployeeRepository(db)
    phone = (user.phone_number or "").strip()
    if phone:
        employee = await repo.get_by_login_account(phone)
        if employee is not None:
            return employee
    uid = str(user.uid or "")
    if uid.startswith("mp_"):
        for item in await repo.list_employees():
            if _platform_uid(item) == uid:
                return item
    return None


async def get_current_employee(db: AsyncSession, user: User) -> dict[str, Any]:
    employee = await resolve_employee_for_user(db, user)
    return {"employee": employee.to_dict() if employee else None}


async def get_pc_login_employee(db: AsyncSession, identifier: str) -> ContentEmployee | None:
    login_id = identifier.strip()
    if not login_id:
        return None
    repo = EmployeeRepository(db)
    employee = await repo.get_by_login_account(login_id)
    if employee is None:
        employee = await repo.get_by_code(login_id)
    return employee


async def _phone_taken(db: AsyncSession, phone: str, *, exclude_user_id: int | None = None) -> bool:
    query = select(User.id).where(User.phone_number == phone, User.is_deleted == 0)
    if exclude_user_id is not None:
        query = query.where(User.id != exclude_user_id)
    result = await db.execute(query)
    return result.scalar_one_or_none() is not None


async def ensure_platform_user(db: AsyncSession, employee: ContentEmployee) -> User:
    phone = employee.login_account
    uid = _platform_uid(employee)
    result = await db.execute(select(User).where(User.uid == uid, User.is_deleted == 0))
    user = result.scalar_one_or_none()
    if user is not None:
        if user.last_login is None:
            user.password_hash = AuthUtils.hash_password(DEFAULT_EMPLOYEE_PASSWORD)
        user.role = await resolve_stored_user_role(db, employee.role)
        if user.phone_number != phone and not await _phone_taken(db, phone, exclude_user_id=user.id):
            user.phone_number = phone
        await db.flush()
        return user
    creator = await db.execute(select(User).where(User.uid == employee.created_by, User.is_deleted == 0))
    creator_user = creator.scalar_one_or_none()
    department_id = creator_user.department_id if creator_user else None
    if department_id is None:
        dept = await db.execute(select(Department).order_by(Department.id.asc()).limit(1))
        department = dept.scalar_one_or_none()
        if department is None:
            raise _employee_error(503, "EMPLOYEE_DEPARTMENT_MISSING", "系统尚未初始化部门")
        department_id = department.id
    username = (employee.name or "员工")[:20]
    clash = await db.execute(select(User.id).where(User.username == username))
    if clash.scalar_one_or_none() is not None:
        username = f"mp{phone[-8:]}"
    user = User(
        username=username,
        uid=uid,
        phone_number=None if await _phone_taken(db, phone) else phone,
        password_hash=AuthUtils.hash_password(DEFAULT_EMPLOYEE_PASSWORD),
        role=await resolve_stored_user_role(db, employee.role),
        department_id=department_id,
    )
    db.add(user)
    await db.flush()
    return user


async def _soft_delete_employee_user(db: AsyncSession, employee: ContentEmployee) -> None:
    result = await db.execute(select(User).where(User.uid == _platform_uid(employee), User.is_deleted == 0))
    user = result.scalar_one_or_none()
    if user is None or user.role == "superadmin":
        return
    hash_suffix = hashlib.sha256(f"{user.uid}:{user.id}".encode()).hexdigest()[:4]
    user.is_deleted = 1
    user.deleted_at = utc_now_naive()
    user.username = f"已注销用户-{hash_suffix}"
    user.phone_number = None
    user.password_hash = "DELETED"
    user.avatar = None
    await db.flush()


def _employee_row(
    employee: ContentEmployee, rough_image_count: int = 0, enterprise_rough_image_count: int = 0
) -> dict[str, Any]:
    data = employee.to_dict()
    data["source"] = "employee"
    data["rough_image_count"] = rough_image_count
    data["enterprise_rough_image_count"] = enterprise_rough_image_count
    return data


def _user_row(user: User, rough_image_count: int = 0, enterprise_rough_image_count: int = 0) -> dict[str, Any]:
    return {
        "id": f"user:{user.uid}",
        "employee_code": user.uid,
        "name": user.username,
        "login_account": user.phone_number or user.uid,
        "current_branch": "",
        "current_department": "",
        "gender": "",
        "age": None,
        "login_port": ["pc"],
        "role": SYSTEM_ROLE_LABELS.get(user.role, user.role),
        "enabled": True,
        "source": "user",
        "avatar": user.avatar,
        "bio": "",
        "last_login_at": format_utc_datetime(user.last_login),
        "created_by": "",
        "created_at": format_utc_datetime(user.created_at),
        "updated_at": format_utc_datetime(user.created_at),
        "rough_image_count": rough_image_count,
        "enterprise_rough_image_count": enterprise_rough_image_count,
        "pmQualificationImages": [],
    }


async def resolve_employee_material_owner(db: AsyncSession, employee_ref: str) -> EmployeeMaterialOwner:
    if employee_ref.startswith("user:"):
        uid = employee_ref.removeprefix("user:")
        result = await db.execute(select(User).where(User.uid == uid, User.is_deleted == 0))
        user = result.scalar_one_or_none()
        if user is None:
            raise _employee_error(404, "EMPLOYEE_NOT_FOUND", "员工不存在")
        return EmployeeMaterialOwner(
            user=user,
            reference=employee_ref,
            source="user",
            name=user.username,
            employee_code=user.uid,
        )

    employee = await EmployeeRepository(db).get(employee_ref)
    if employee is None:
        raise _employee_error(404, "EMPLOYEE_NOT_FOUND", "员工不存在")
    uid = _platform_uid(employee)
    result = await db.execute(select(User).where(User.uid == uid, User.is_deleted == 0))
    user = result.scalar_one_or_none()
    if user is None:
        user = await ensure_platform_user(db, employee)
        await db.commit()
        await db.refresh(user)
    return EmployeeMaterialOwner(
        user=user,
        reference=employee.id,
        source="employee",
        name=employee.name,
        employee_code=employee.employee_code,
    )


async def _employee_listing_items(db: AsyncSession, *, keyword: str | None = None) -> list[dict[str, Any]]:
    keyword = keyword.strip() if keyword else None
    employees = await EmployeeRepository(db).list_employees(keyword=keyword)
    # 员工开通的平台账号 uid 以 mp_ 开头，列表里已有对应员工行，避免重复加载。
    query = select(User).where(User.is_deleted == 0, ~User.uid.startswith("mp_"))
    if keyword:
        escaped = keyword.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        pattern = f"%{escaped}%"
        query = query.where(
            or_(
                User.username.ilike(pattern, escape="\\"),
                User.uid.ilike(pattern, escape="\\"),
                User.phone_number.ilike(pattern, escape="\\"),
            )
        )
    users = list((await db.execute(query)).scalars().all())
    owner_uids = [*(_platform_uid(employee) for employee in employees), *(str(user.uid) for user in users)]
    repository = MaterialLibraryRepository(db)
    counts = await repository.count_private_rough_images_by_owner(owner_uids)
    enterprise_counts = await repository.count_enterprise_rough_images_by_owner(owner_uids)
    rows: list[tuple[Any, dict[str, Any]]] = [
        (
            item.created_at,
            _employee_row(item, counts.get(_platform_uid(item), 0), enterprise_counts.get(_platform_uid(item), 0)),
        )
        for item in employees
    ]
    rows.extend(
        (user.created_at, _user_row(user, counts.get(str(user.uid), 0), enterprise_counts.get(str(user.uid), 0)))
        for user in users
    )
    rows.sort(key=lambda item: item[0] or utc_now_naive(), reverse=True)
    return [row for _, row in rows]


async def list_employees(
    db: AsyncSession,
    keyword: str | None = None,
    branch: str | None = None,
    department: str | None = None,
) -> dict[str, Any]:
    all_items = await _employee_listing_items(db, keyword=None)
    branches = sorted(
        {(row.get("current_branch") or "").strip() for row in all_items if (row.get("current_branch") or "").strip()}
    )
    departments = sorted(
        {
            (row.get("current_department") or "").strip()
            for row in all_items
            if (row.get("current_department") or "").strip()
        }
    )
    employees = filter_traffic_employees(all_items, keyword=keyword, branch=branch, department=department)
    return {
        "employees": employees,
        "total": len(employees),
        "branches": branches,
        "departments": departments,
    }


async def export_employees(db: AsyncSession) -> bytes:
    listing = await list_employees(db)
    employees = sorted(
        listing["employees"],
        key=lambda employee: (
            not (employee.get("current_branch") or "").strip(),
            (employee.get("current_branch") or "").strip(),
            -(employee.get("enterprise_rough_image_count") or 0),
        ),
    )
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "员工管理"
    sheet.append(
        [
            "序号",
            "员工编码",
            "姓名",
            "当前分部",
            "当前部门",
            "登录账号",
            "性别",
            "年龄",
            "登录端口",
            "角色",
            "毛坯图上传数（企业共享）",
            "状态",
        ]
    )
    for index, employee in enumerate(employees, start=1):
        ports = employee.get("login_port") or []
        sheet.append(
            [
                index,
                employee["employee_code"],
                employee["name"],
                employee.get("current_branch"),
                employee.get("current_department"),
                employee["login_account"],
                {"male": "男", "female": "女"}.get(employee.get("gender"), employee.get("gender") or "-"),
                employee["age"] if employee.get("age") is not None else "-",
                "&".join(label for port, label in (("pc", "PC"), ("app", "APP")) if port in ports) or "-",
                employee["role"],
                employee["enterprise_rough_image_count"],
                "启用" if employee["enabled"] else "禁用",
            ]
        )
        # 原表文本保持文本类型，保留账号前导零，也不将名称当作 Excel 公式。
        for cell in sheet[index + 1]:
            if isinstance(cell.value, str):
                cell.data_type = "s"
    for cell in sheet[1]:
        cell.font = Font(bold=True)
    for column, width in zip("ABCDEFGHIJKLM", (8, 24, 22, 22, 22, 22, 10, 10, 16, 18, 32, 32, 12), strict=True):
        sheet.column_dimensions[column].width = width
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    output = io.BytesIO()
    workbook.save(output)
    return output.getvalue()


def _traffic_created_bounds(
    date_from: date | None, date_to: date | None
) -> tuple[datetime | None, datetime | None]:
    if date_from and date_to and date_from > date_to:
        raise _employee_error(422, "TRAFFIC_DATE_RANGE_INVALID", "开始日期不能晚于结束日期")
    created_from = (
        datetime.combine(date_from, time.min, SHANGHAI_TZ).astimezone(UTC).replace(tzinfo=None) if date_from else None
    )
    created_before = (
        datetime.combine(date_to + timedelta(days=1), time.min, SHANGHAI_TZ).astimezone(UTC).replace(tzinfo=None)
        if date_to
        else None
    )
    return created_from, created_before


def _traffic_summary(rows: list[dict[str, Any]]) -> dict[str, int]:
    return {
        "decoration": sum(row["decoration_count"] for row in rows),
        "review_notes": sum(row["review_notes_count"] for row in rows),
        "personal_generated": sum(row["personal_generated_count"] for row in rows),
        "enterprise_generated": sum(row["enterprise_generated_count"] for row in rows),
        "case_shares": sum(row["case_share_count"] for row in rows),
        "unit_rough_uploads": sum(row["unit_rough_upload_count"] for row in rows),
        "aerial_downloads": sum(row["aerial_download_count"] for row in rows),
    }


def _traffic_uploader_aliases(row: dict[str, Any], *, platform_username: str | None = None) -> set[str]:
    aliases: set[str] = set()
    for key in ("name", "login_account"):
        value = str(row.get(key) or "").strip()
        if value:
            aliases.add(value.casefold())
    if platform_username and str(platform_username).strip():
        aliases.add(str(platform_username).strip().casefold())
    return aliases


async def list_traffic_stats(
    db: AsyncSession,
    *,
    keyword: str | None = None,
    branch: str | None = None,
    department: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
) -> dict[str, Any]:
    from yuxi.repositories.content_repository import ContentRepository

    created_from, created_before = _traffic_created_bounds(date_from, date_to)
    listing = await list_employees(db)
    rows = listing["employees"]
    owner_uids = [traffic_owner_uid(row) for row in rows]
    content_repo = ContentRepository(db)
    content_counts = await content_repo.count_generated_tasks_by_owner(
        owner_uids, created_from=created_from, created_before=created_before
    )
    materials = MaterialLibraryRepository(db, include_shared=True)
    personal_counts = await materials.count_personal_generated_images_by_owner(
        owner_uids, created_from=created_from, created_before=created_before
    )
    enterprise_counts = await materials.count_enterprise_generated_images_by_owner(
        owner_uids, created_from=created_from, created_before=created_before
    )
    case_share_counts = await materials.count_case_shares_by_owner(
        owner_uids, created_from=created_from, created_before=created_before
    )
    from yuxi.services.admin_platform_bundle_service import (
        count_unit_gallery_rough_uploads_by_owner,
        get_admin_platform_bundle,
    )
    from yuxi.services.estate_aerial_video_service import ESTATE_AERIAL_VIDEO_DOWNLOAD_EVENT

    aerial_download_counts = await content_repo.count_analytics_events_by_uid(
        ESTATE_AERIAL_VIDEO_DOWNLOAD_EVENT,
        owner_uids,
        created_from=created_from,
        created_before=created_before,
    )
    platform_users = (
        await db.execute(select(User).where(User.uid.in_(owner_uids), User.is_deleted == 0))
    ).scalars().all()
    usernames_by_uid = {str(user.uid): str(user.username or "") for user in platform_users}
    bundle_payload = await get_admin_platform_bundle(db)
    bundle = bundle_payload.get("bundle") if isinstance(bundle_payload.get("bundle"), dict) else {}
    owner_uid_to_aliases = {
        owner_uid: _traffic_uploader_aliases(row, platform_username=usernames_by_uid.get(owner_uid))
        for row, owner_uid in zip(rows, owner_uids, strict=True)
    }
    unit_rough_counts = count_unit_gallery_rough_uploads_by_owner(
        bundle,
        owner_uid_to_aliases,
        created_from=created_from,
        created_before=created_before,
    )
    for row, owner_uid in zip(rows, owner_uids, strict=True):
        content = content_counts.get(owner_uid, {})
        row["case_share_uid"] = owner_uid
        row["decoration_count"] = content.get("装修家居", 0)
        row["review_notes_count"] = content.get("好评笔记", 0)
        row["personal_generated_count"] = personal_counts.get(owner_uid, 0)
        row["enterprise_generated_count"] = enterprise_counts.get(owner_uid, 0)
        row["case_share_count"] = case_share_counts.get(owner_uid, 0)
        row["unit_rough_upload_count"] = unit_rough_counts.get(owner_uid, 0)
        row["aerial_download_count"] = aerial_download_counts.get(owner_uid, 0)
    branches = sorted({row.get("current_branch") or "" for row in rows if row.get("current_branch")})
    departments = sorted({row.get("current_department") or "" for row in rows if row.get("current_department")})
    filtered = filter_traffic_employees(rows, keyword=keyword, branch=branch, department=department)
    return {
        "summary": _traffic_summary(filtered),
        "branches": branches,
        "departments": departments,
        "employees": filtered,
        "total": len(filtered),
    }


async def export_traffic_stats(
    db: AsyncSession,
    *,
    keyword: str | None = None,
    branch: str | None = None,
    department: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
) -> bytes:
    listing = await list_traffic_stats(
        db, keyword=keyword, branch=branch, department=department, date_from=date_from, date_to=date_to
    )
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "数据概览"
    sheet.append(
        [
            "序号",
            "姓名",
            "手机号码",
            "员工编码",
            "装修家居",
            "好评笔记",
            "生图（个人素材）",
            "生图（企业共享）",
            "案例分享",
            "毛坯图上传数",
            "航拍下载量",
            "所属门店",
            "所属部门",
        ]
    )
    for index, employee in enumerate(listing["employees"], start=1):
        sheet.append(
            [
                index,
                employee["name"],
                employee["login_account"],
                employee["employee_code"],
                employee["decoration_count"],
                employee["review_notes_count"],
                employee["personal_generated_count"],
                employee["enterprise_generated_count"],
                employee["case_share_count"],
                employee["unit_rough_upload_count"],
                employee["aerial_download_count"],
                employee.get("current_branch") or "",
                employee.get("current_department") or "",
            ]
        )
        for cell in sheet[index + 1]:
            if isinstance(cell.value, str):
                cell.data_type = "s"
    for cell in sheet[1]:
        cell.font = Font(bold=True)
    output = io.BytesIO()
    workbook.save(output)
    return output.getvalue()


async def create_employee(db: AsyncSession, user: User, payload: EmployeeCreate) -> dict[str, Any]:
    repo = EmployeeRepository(db)
    employee_code = _normalize_text(payload.employee_code, field="员工编码")
    login_account = _normalize_text(payload.login_account, field="登录账号")
    role = _normalize_text(payload.role, field="角色")
    await require_role(db, role)
    if await repo.get_by_code(employee_code):
        raise _employee_error(409, "EMPLOYEE_CODE_EXISTS", "员工编码已存在")
    if await repo.get_by_login_account(login_account):
        raise _employee_error(409, "EMPLOYEE_LOGIN_EXISTS", "登录账号已存在")
    try:
        employee = await repo.create(
            {
                "id": str(uuid.uuid4()),
                "employee_code": employee_code,
                "name": _normalize_text(payload.name, field="姓名"),
                "login_account": login_account,
                "current_branch": (payload.current_branch or "").strip(),
                "current_department": (payload.current_department or "").strip(),
                "gender": payload.gender,
                "age": payload.age,
                "login_port": _normalize_login_ports(payload.login_port),
                "role": role,
                "enabled": payload.enabled,
                "created_by": str(user.uid),
            }
        )
        await ensure_platform_user(db, employee)
    except IntegrityError as exc:
        raise _employee_error(409, "EMPLOYEE_DUPLICATE", "员工编码或登录账号已存在") from exc
    await invalidate_role_member_count_cache()
    return {"employee": employee.to_dict()}


async def update_employee(db: AsyncSession, employee_pk: str, payload: EmployeeUpdate) -> dict[str, Any]:
    repo = EmployeeRepository(db)
    employee = await repo.get(employee_pk)
    if employee is None:
        raise _employee_error(404, "EMPLOYEE_NOT_FOUND", "员工不存在")
    data = payload.model_dump(exclude_unset=True)
    if "employee_code" in data:
        data["employee_code"] = _normalize_text(data["employee_code"], field="员工编码")
        if await repo.get_by_code(data["employee_code"], exclude_id=employee.id):
            raise _employee_error(409, "EMPLOYEE_CODE_EXISTS", "员工编码已存在")
    if "name" in data:
        data["name"] = _normalize_text(data["name"], field="姓名")
    if "login_account" in data:
        data["login_account"] = _normalize_text(data["login_account"], field="登录账号")
        if await repo.get_by_login_account(data["login_account"], exclude_id=employee.id):
            raise _employee_error(409, "EMPLOYEE_LOGIN_EXISTS", "登录账号已存在")
    if "current_branch" in data:
        data["current_branch"] = (data["current_branch"] or "").strip()
    if "current_department" in data:
        data["current_department"] = (data["current_department"] or "").strip()
    if "login_port" in data:
        data["login_port"] = _normalize_login_ports(data["login_port"])
    if "role" in data:
        data["role"] = _normalize_text(data["role"], field="角色")
        await require_role(db, data["role"], allow_disabled=data["role"] == employee.role)
    try:
        employee = await repo.update(employee, data)
        await ensure_platform_user(db, employee)
    except IntegrityError as exc:
        raise _employee_error(409, "EMPLOYEE_DUPLICATE", "员工编码或登录账号已存在") from exc
    await invalidate_role_member_count_cache()
    return {"employee": employee.to_dict()}


async def delete_employee(db: AsyncSession, employee_pk: str) -> dict[str, Any]:
    repo = EmployeeRepository(db)
    employee = await repo.get(employee_pk)
    if employee is None:
        raise _employee_error(404, "EMPLOYEE_NOT_FOUND", "员工不存在")
    await _soft_delete_employee_user(db, employee)
    await repo.delete(employee)
    await invalidate_role_member_count_cache()
    return {"success": True, "id": employee_pk}
