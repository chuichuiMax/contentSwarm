from __future__ import annotations

import uuid
from typing import Any

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from yuxi.content.service_entry_form import FIELD_SELECT_OPTIONS
from yuxi.repositories.process_standard_repository import ProcessStandardRepository
from yuxi.repositories.project_stage_repository import ProjectStageRepository
from yuxi.storage.postgres.models_business import User

DEFAULT_PROJECT_STAGES: tuple[str, ...] = tuple(FIELD_SELECT_OPTIONS["项目阶段"])
MAX_PROJECT_STAGES = 8


class ProjectStageCreate(BaseModel):
    name: str = Field(min_length=1, max_length=64)


class ProjectStageUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=64)


def _error(status_code: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status_code, detail={"error": {"code": code, "message": message}})


def _normalize_name(value: str) -> str:
    normalized = value.strip()
    if not normalized:
        raise _error(422, "PROJECT_STAGE_INVALID_FIELD", "项目阶段名称不能为空")
    return normalized


async def ensure_default_project_stages(db: AsyncSession) -> None:
    repo = ProjectStageRepository(db)
    if await repo.has_any():
        return
    for index, name in enumerate(DEFAULT_PROJECT_STAGES, start=1):
        await repo.create(
            {
                "id": str(uuid.uuid4()),
                "name": name,
                "sort_order": index,
                "created_by": "system",
            }
        )


async def list_project_stages(db: AsyncSession) -> dict[str, Any]:
    await ensure_default_project_stages(db)
    items = await ProjectStageRepository(db).list_items()
    return {"project_stages": [item.to_dict() for item in items], "total": len(items)}


async def list_project_stage_names(db: AsyncSession) -> list[str]:
    await ensure_default_project_stages(db)
    return await ProjectStageRepository(db).list_names()


async def create_project_stage(db: AsyncSession, user: User, payload: ProjectStageCreate) -> dict[str, Any]:
    await ensure_default_project_stages(db)
    repo = ProjectStageRepository(db)
    name = _normalize_name(payload.name)
    if await repo.count() >= MAX_PROJECT_STAGES:
        raise _error(422, "PROJECT_STAGE_LIMIT", f"项目阶段最多 {MAX_PROJECT_STAGES} 个")
    if await repo.get_by_name(name):
        raise _error(409, "PROJECT_STAGE_EXISTS", "该项目阶段已存在")
    try:
        item = await repo.create(
            {
                "id": str(uuid.uuid4()),
                "name": name,
                "sort_order": await repo.max_sort_order() + 1,
                "created_by": str(user.uid),
            }
        )
    except IntegrityError as exc:
        raise _error(409, "PROJECT_STAGE_EXISTS", "该项目阶段已存在") from exc
    return {"project_stage": item.to_dict()}


async def update_project_stage(db: AsyncSession, item_id: str, payload: ProjectStageUpdate) -> dict[str, Any]:
    repo = ProjectStageRepository(db)
    item = await repo.get(item_id)
    if item is None:
        raise _error(404, "PROJECT_STAGE_NOT_FOUND", "项目阶段不存在")
    name = _normalize_name(payload.name)
    if name != item.name:
        existing = await repo.get_by_name(name)
        if existing is not None:
            raise _error(409, "PROJECT_STAGE_EXISTS", "该项目阶段已存在")
        previous_name = item.name
        try:
            item = await repo.update(item, {"name": name})
        except IntegrityError as exc:
            raise _error(409, "PROJECT_STAGE_EXISTS", "该项目阶段已存在") from exc
        await ProcessStandardRepository(db).replace_project_stage(previous_name, name)
    return {"project_stage": item.to_dict()}


async def delete_project_stage(db: AsyncSession, item_id: str) -> dict[str, Any]:
    repo = ProjectStageRepository(db)
    item = await repo.get(item_id)
    if item is None:
        raise _error(404, "PROJECT_STAGE_NOT_FOUND", "项目阶段不存在")
    stage_name = item.name
    await repo.delete(item)
    await ProcessStandardRepository(db).remove_project_stage(stage_name)
    return {"success": True, "id": item_id}
