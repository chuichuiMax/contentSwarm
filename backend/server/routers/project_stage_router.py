from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from server.utils.auth_middleware import get_db, get_required_user
from yuxi.services.project_stage_service import (
    ProjectStageCreate,
    ProjectStageUpdate,
    create_project_stage,
    delete_project_stage,
    list_project_stages,
    update_project_stage,
)
from yuxi.storage.postgres.models_business import User

content_project_stages = APIRouter(
    prefix="/content-project-stages",
    tags=["content-project-stages"],
)


@content_project_stages.get("")
async def list_content_project_stages(
    current_user: User = Depends(get_required_user),
    db: AsyncSession = Depends(get_db),
):
    return await list_project_stages(db)


@content_project_stages.post("")
async def create_content_project_stage(
    payload: ProjectStageCreate,
    current_user: User = Depends(get_required_user),
    db: AsyncSession = Depends(get_db),
):
    return await create_project_stage(db, current_user, payload)


@content_project_stages.patch("/{item_id}")
async def update_content_project_stage(
    item_id: str,
    payload: ProjectStageUpdate,
    current_user: User = Depends(get_required_user),
    db: AsyncSession = Depends(get_db),
):
    return await update_project_stage(db, item_id, payload)


@content_project_stages.delete("/{item_id}")
async def delete_content_project_stage(
    item_id: str,
    current_user: User = Depends(get_required_user),
    db: AsyncSession = Depends(get_db),
):
    return await delete_project_stage(db, item_id)
