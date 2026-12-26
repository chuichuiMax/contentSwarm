"""List ERP projects under an estate_buildings row."""

from __future__ import annotations

from typing import Any

from sqlalchemy import bindparam, text
from sqlalchemy.ext.asyncio import AsyncSession

from yuxi.repositories.employee_repository import EmployeeRepository
from yuxi.repositories.estate_building_repository import EstateBuildingRepository
from yuxi.services.estate_building_service import _error
from yuxi.services.estate_erp_units import erp_estate_codes
from yuxi.services.hi_run_designer_service import normalize_designer_store, looks_like_employee_code
from yuxi.services.estate_city_showroom import project_is_city_showroom, project_list_sort_key
from yuxi.services.estate_viewable_site import project_is_viewable
from yuxi.services.pm_qualification_match import branch_matches

PHASE_STATUS_ID = {"设计": 1, "在建": 2, "竣工": 3}
_SHOW_MANAGER_PHASES = frozenset({"在建", "竣工"})


async def _resolve_person(
    repo: EmployeeRepository,
    *,
    staff_code: str | None,
    staff_name: str | None,
    store_name: str | None,
    role: str,
) -> dict[str, Any]:
    code = (staff_code or "").strip()
    label = (staff_name or "").strip()
    if not code and looks_like_employee_code(label):
        code = label
        label = ""
    employee = await repo.get_by_code(code) if code else None
    if employee is None and label:
        hits = [row for row in await repo.list_employees(keyword=label) if row.name == label]
        if len(hits) == 1:
            employee = hits[0]
        elif hits:
            store = (store_name or "").strip()
            for row in hits:
                if store and branch_matches(store, row.current_branch or ""):
                    employee = row
                    break
            if employee is None:
                for row in hits:
                    if store and branch_matches(normalize_designer_store(row.current_branch or "", store), store):
                        employee = row
                        break
    display_name = employee.name if employee else (label or code)
    branch = (employee.current_branch if employee else "") or (store_name or "")
    api_store = normalize_designer_store(branch, store_name or "")
    phone = employee.login_account if employee else ""
    info_name = employee.name if employee else display_name
    pm_images = [str(u).strip() for u in (employee.pm_qualification_images or []) if str(u).strip()] if employee else []
    return {
        "role": role,
        "employeeId": employee.id if employee else "",
        "employeeCode": employee.employee_code if employee else code,
        "name": display_name,
        "store": branch,
        "phone": phone,
        "designerApiName": info_name,
        "designerApiStore": api_store,
        "pmQualificationImages": pm_images,
    }


async def list_estate_building_projects(
    db: AsyncSession,
    building_id: str,
    *,
    phase: str,
) -> dict[str, Any]:
    if phase not in PHASE_STATUS_ID:
        raise _error(422, "ESTATE_PROJECT_INVALID_PHASE", "阶段必须是 设计、在建 或 竣工")

    building = await EstateBuildingRepository(db).get(building_id)
    if building is None:
        raise _error(404, "ESTATE_BUILDING_NOT_FOUND", "楼盘不存在")

    codes = erp_estate_codes(building.code, building.detail_profile)
    if not codes:
        return {"phase": phase, "projects": [], "total": 0}

    status_id = PHASE_STATUS_ID[phase]
    stmt = text(
        """
        select id, code, address, project_status_id, project_status_name,
               desiginer_code, desiginer_name,
               project_manager_code, project_manager_name,
               store_name
        from project_informations
        where status = 1
          and project_status_id = :status_id
          and estate_information_code in :codes
        order by created_at desc, id desc
        """
    ).bindparams(bindparam("codes", expanding=True))
    result = await db.execute(stmt, {"status_id": status_id, "codes": codes})
    rows = result.mappings().all()
    employee_repo = EmployeeRepository(db)
    projects: list[dict[str, Any]] = []
    for row in rows:
        address = str(row["address"] or "").strip() or str(row["code"] or "")
        designer = await _resolve_person(
            employee_repo,
            staff_code=str(row["desiginer_code"] or ""),
            staff_name=str(row["desiginer_name"] or ""),
            store_name=str(row["store_name"] or ""),
            role="designer",
        )
        manager = await _resolve_person(
            employee_repo,
            staff_code=str(row["project_manager_code"] or ""),
            staff_name=str(row["project_manager_name"] or ""),
            store_name=str(row["store_name"] or ""),
            role="manager",
        )
        estate_name = str(building.name or "")
        viewable = project_is_viewable(estate_name, address)
        city_showroom = project_is_city_showroom(str(row["code"] or ""))
        projects.append(
            {
                "id": str(row["id"]),
                "code": str(row["code"] or ""),
                "title": address,
                "address": address,
                "viewable": viewable,
                "cityShowroom": city_showroom,
                "projectStatusId": int(row["project_status_id"] or 0),
                "projectStatusName": str(row["project_status_name"] or ""),
                "storeName": str(row["store_name"] or ""),
                "designer": designer,
                "manager": manager,
                "showManager": phase in _SHOW_MANAGER_PHASES,
            }
        )
    projects.sort(key=project_list_sort_key)
    return {"phase": phase, "projects": projects, "total": len(projects)}