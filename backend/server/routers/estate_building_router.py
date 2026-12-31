from typing import Literal

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from server.utils.auth_middleware import get_db, get_required_user
from yuxi.services.employee_service import resolve_employee_for_user
from yuxi.services.estate_building_region_sort import region_key_from_branch
from yuxi.services.admin_platform_bundle_service import (
    AdminPlatformBundleBody,
    ensure_admin_platform_bundle_table,
    get_admin_platform_bundle,
    put_admin_platform_bundle,
    resolve_admin_platform_bundle_get,
    list_unit_gallery_images_from_bundle,
    list_unit_gallery_links_from_bundle,
    list_unit_galleries_from_bundle,
    update_unit_gallery_link_in_bundle,
)
from yuxi.services.estate_roster_access import (
    assert_estate_building_allowed,
    resolve_estate_roster_access,
)
from yuxi.services.estate_building_service import (
    DEFAULT_ESTATE_LIST_PAGE_SIZE,
    MAX_ESTATE_LIST_PAGE_SIZE,
    EstateBuildingCreate,
    EstateBuildingPatch,
    EstateFloorPlanInput,
    EstateFloorPlansPut,
    append_estate_building_floor_plan,
    delete_estate_building_floor_plan,
    patch_estate_building_floor_plan,
    EstateBuildingManagerPatch,
    create_estate_building,
    patch_estate_building_manager,
    delete_estate_building,
    floor_plan_image_upload_target,
    patch_estate_building,
    get_estate_building,
    list_estate_buildings,
    plan_upload_target,
    replace_estate_building_floor_plans,
)
from yuxi.services.estate_aerial_video_service import (
    EstateAerialVideoCreate,
    create_estate_aerial_video,
    delete_estate_aerial_video,
    list_estate_aerial_videos,
    record_estate_aerial_video_download,
    upload_estate_aerial_video_file,
)
from yuxi.services.estate_project_service import list_estate_building_projects
from yuxi.repositories.employee_repository import EmployeeRepository
from yuxi.services.hi_run_designer_service import fetch_designer_info_sync
from yuxi.storage.minio import (
    public_storage_site_path,
    upload_building_news_media_to_minio,
    upload_unit_gallery_media_to_minio,
)
from yuxi.storage.minio.client import get_minio_client
from yuxi.storage.postgres.models_business import User
from yuxi.utils.upload_utils import read_upload_with_limit

PLAN_FILE_MAX_BYTES = 300 * 1024 * 1024
FLOOR_PLAN_IMAGE_MAX_BYTES = 20 * 1024 * 1024

estate_buildings = APIRouter(prefix="/estate-buildings", tags=["estate-buildings"])


async def _roster_access(db: AsyncSession, user: User):
    employee = await resolve_employee_for_user(db, user)
    return await resolve_estate_roster_access(db, user, employee)


def _require_roster_mutation(access, building_id: str) -> None:
    assert_estate_building_allowed(access, building_id)


@estate_buildings.get("/roster-access")
async def estate_roster_access_route(
    current_user: User = Depends(get_required_user),
    db: AsyncSession = Depends(get_db),
):
    access = await _roster_access(db, current_user)
    return access.to_api_dict()


@estate_buildings.get("/admin-platform/unit-gallery-images")
async def list_unit_gallery_images_route(
    folder_id: str = Query(..., alias="folderId"),
    current_user: User = Depends(get_required_user),
    db: AsyncSession = Depends(get_db),
):
    del current_user
    await ensure_admin_platform_bundle_table(db)
    images = await list_unit_gallery_images_from_bundle(db, folder_id)
    return {"images": images}


@estate_buildings.get("/admin-platform/unit-gallery-links")
async def list_unit_gallery_links_route(
    folder_id: str = Query(..., alias="folderId"),
    current_user: User = Depends(get_required_user),
    db: AsyncSession = Depends(get_db),
):
    del current_user
    await ensure_admin_platform_bundle_table(db)
    links = await list_unit_gallery_links_from_bundle(db, folder_id)
    return {"links": links}


class UnitGalleryLinkUpdateBody(BaseModel):
    folder_id: str = Field(min_length=1, alias="folderId")
    material_type: str = Field(default="毛坯图", max_length=32, alias="materialType")
    design_style: str = Field(default="", max_length=64, alias="designStyle")
    remark: str = Field(default="", max_length=200)
    url: str = Field(min_length=1, max_length=500)

    model_config = {"populate_by_name": True}


@estate_buildings.put("/admin-platform/unit-gallery-links/{link_id}")
async def update_unit_gallery_link_route(
    link_id: str,
    body: UnitGalleryLinkUpdateBody,
    current_user: User = Depends(get_required_user),
    db: AsyncSession = Depends(get_db),
):
    await ensure_admin_platform_bundle_table(db)
    try:
        return await update_unit_gallery_link_in_bundle(
            db,
            link_id=link_id,
            folder_id=body.folder_id,
            material_type=body.material_type,
            design_style=body.design_style,
            remark=body.remark,
            url=body.url,
            updated_by=str(current_user.uid),
        )
    except ValueError as exc:
        msg = str(exc)
        status = 404 if "不存在" in msg else 422
        raise HTTPException(status_code=status, detail=msg) from exc


@estate_buildings.put("/{building_id}/floor-plans")
async def put_floor_plans_route(
    building_id: str,
    body: EstateFloorPlansPut,
    current_user: User = Depends(get_required_user),
    db: AsyncSession = Depends(get_db),
):
    access = await _roster_access(db, current_user)
    _require_roster_mutation(access, building_id)
    try:
        return await replace_estate_building_floor_plans(db, building_id, body)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@estate_buildings.post("/{building_id}/floor-plans")
async def post_floor_plan_route(
    building_id: str,
    body: EstateFloorPlanInput,
    current_user: User = Depends(get_required_user),
    db: AsyncSession = Depends(get_db),
):
    access = await _roster_access(db, current_user)
    _require_roster_mutation(access, building_id)
    try:
        return await append_estate_building_floor_plan(db, building_id, body)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@estate_buildings.patch("/{building_id}/floor-plans/{plan_id}")
async def patch_floor_plan_route(
    building_id: str,
    plan_id: str,
    body: EstateFloorPlanInput,
    current_user: User = Depends(get_required_user),
    db: AsyncSession = Depends(get_db),
):
    access = await _roster_access(db, current_user)
    _require_roster_mutation(access, building_id)
    try:
        return await patch_estate_building_floor_plan(db, building_id, plan_id, body)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@estate_buildings.delete("/{building_id}/floor-plans/{plan_id}")
async def delete_floor_plan_route(
    building_id: str,
    plan_id: str,
    current_user: User = Depends(get_required_user),
    db: AsyncSession = Depends(get_db),
):
    access = await _roster_access(db, current_user)
    _require_roster_mutation(access, building_id)
    try:
        return await delete_estate_building_floor_plan(db, building_id, plan_id)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@estate_buildings.get("/{building_id}/aerial-videos")
async def list_aerial_videos_route(
    building_id: str,
    current_user: User = Depends(get_required_user),
    db: AsyncSession = Depends(get_db),
):
    access = await _roster_access(db, current_user)
    assert_estate_building_allowed(access, building_id)
    videos = await list_estate_aerial_videos(db, building_id)
    return {"videos": videos}


@estate_buildings.post("/{building_id}/aerial-videos/upload")
async def upload_aerial_video_file_route(
    building_id: str,
    file: UploadFile = File(...),
    current_user: User = Depends(get_required_user),
    db: AsyncSession = Depends(get_db),
):
    access = await _roster_access(db, current_user)
    _require_roster_mutation(access, building_id)
    try:
        await get_estate_building(db, building_id)
    except HTTPException as exc:
        if exc.status_code == 404:
            raise HTTPException(status_code=404, detail="楼盘不存在") from exc
        raise
    try:
        return await upload_estate_aerial_video_file(file)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@estate_buildings.post("/{building_id}/aerial-videos")
async def create_aerial_video_route(
    building_id: str,
    body: EstateAerialVideoCreate,
    current_user: User = Depends(get_required_user),
    db: AsyncSession = Depends(get_db),
):
    access = await _roster_access(db, current_user)
    _require_roster_mutation(access, building_id)
    employee = await resolve_employee_for_user(db, current_user)
    uploader = str((employee.name if employee else "") or current_user.username or "").strip()
    return await create_estate_aerial_video(db, building_id, body, uploader=uploader)


@estate_buildings.post("/{building_id}/aerial-videos/{video_id}/download")
async def record_aerial_video_download_route(
    building_id: str,
    video_id: str,
    current_user: User = Depends(get_required_user),
    db: AsyncSession = Depends(get_db),
):
    access = await _roster_access(db, current_user)
    assert_estate_building_allowed(access, building_id)
    await record_estate_aerial_video_download(
        db,
        uid=str(current_user.uid),
        building_id=building_id,
        video_id=video_id,
    )
    await db.commit()
    return {"ok": True}


@estate_buildings.delete("/{building_id}/aerial-videos/{video_id}")
async def delete_aerial_video_route(
    building_id: str,
    video_id: str,
    current_user: User = Depends(get_required_user),
    db: AsyncSession = Depends(get_db),
):
    access = await _roster_access(db, current_user)
    _require_roster_mutation(access, building_id)
    return await delete_estate_aerial_video(db, building_id, video_id)


@estate_buildings.post("/{building_id}/floor-plans/upload")
async def upload_floor_plan_image_route(
    building_id: str,
    file: UploadFile = File(...),
    current_user: User = Depends(get_required_user),
    db: AsyncSession = Depends(get_db),
):
    access = await _roster_access(db, current_user)
    _require_roster_mutation(access, building_id)
    try:
        await get_estate_building(db, building_id)
    except HTTPException as exc:
        if exc.status_code == 404:
            raise HTTPException(status_code=404, detail="楼盘不存在") from exc
        raise
    try:
        _, object_name, content_type = floor_plan_image_upload_target(building_id, file.filename or "")
        data = await read_upload_with_limit(
            file,
            max_size_bytes=FLOOR_PLAN_IMAGE_MAX_BYTES,
            too_large_message="户型图不能超过 20MB",
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if not data:
        raise HTTPException(status_code=422, detail="文件是空的")
    await get_minio_client().aupload_file("public", object_name, data, content_type=content_type)
    return {"url": f"/public/{object_name}"}


@estate_buildings.get("/{building_id}/unit-galleries")
async def list_unit_galleries_route(
    building_id: str,
    unit_id: str | None = Query(default=None, alias="unitId"),
    current_user: User = Depends(get_required_user),
    db: AsyncSession = Depends(get_db),
):
    del current_user
    await ensure_admin_platform_bundle_table(db)
    folders = await list_unit_galleries_from_bundle(db, building_id, unit_id=unit_id)
    return {"folders": folders}


@estate_buildings.get("/admin-platform/bundle")
async def get_admin_platform_bundle_route(
    request: Request,
    response: Response,
    scope: Literal["full", "light"] = Query(default="light"),
    building_id: str | None = Query(default=None, alias="buildingId"),
    current_user: User = Depends(get_required_user),
    db: AsyncSession = Depends(get_db),
):
    del current_user
    await ensure_admin_platform_bundle_table(db)
    payload = await get_admin_platform_bundle(db)
    body, status, headers = resolve_admin_platform_bundle_get(
        payload,
        scope=scope,
        building_id=building_id,
        if_none_match=request.headers.get("if-none-match"),
    )
    if status == 304:
        return Response(status_code=304, headers=headers)
    response.headers.update(headers)
    return body


@estate_buildings.put("/admin-platform/bundle")
async def put_admin_platform_bundle_route(
    body: AdminPlatformBundleBody,
    current_user: User = Depends(get_required_user),
    db: AsyncSession = Depends(get_db),
):
    await ensure_admin_platform_bundle_table(db)
    try:
        return await put_admin_platform_bundle(db, body.bundle, updated_by=str(current_user.uid))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@estate_buildings.post("/admin-platform/plan-files")
async def upload_plan_file(
    file: UploadFile = File(...),
    current_user: User = Depends(get_required_user),
):
    """前期产品附件（文档/图片）存到公开目录，PC 与小程序用返回地址打开。"""
    del current_user
    try:
        name, object_name, content_type = plan_upload_target(file.filename or "")
        data = await read_upload_with_limit(
            file,
            max_size_bytes=PLAN_FILE_MAX_BYTES,
            too_large_message="文件不能超过 300MB",
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if not data:
        raise HTTPException(status_code=422, detail="文件是空的")
    await get_minio_client().aupload_file("public", object_name, data, content_type=content_type)
    return {"name": name, "url": f"/public/{object_name}"}


@estate_buildings.post("/admin-platform/building-news-media/upload")
async def upload_building_news_media_route(
    file: UploadFile = File(...),
    current_user: User = Depends(get_required_user),
):
    """楼盘动态配图：OSS public，小程序与 PC 通过 bundle 共用。"""
    del current_user
    try:
        media_url, media_type = await upload_building_news_media_to_minio(file)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    public_path = public_storage_site_path(media_url)
    return {
        "success": True,
        "image_url": public_path,
        "url": public_path,
        "mediaType": media_type,
    }


@estate_buildings.post("/admin-platform/unit-gallery-media/upload")
async def upload_unit_gallery_media_route(
    file: UploadFile = File(...),
    current_user: User = Depends(get_required_user),
):
    """户型图库上传图片或视频，与小程序 unit-gallery-images/upload 同源存储。"""
    del current_user
    try:
        media_url, media_type = await upload_unit_gallery_media_to_minio(file)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    public_path = public_storage_site_path(media_url)
    return {
        "success": True,
        "image_url": public_path,
        "url": public_path,
        "mediaType": media_type,
    }


@estate_buildings.get("/designer-info")
async def get_designer_info_route(
    name: str = Query(min_length=1),
    store: str = Query(default=""),
):
    """设计师资料（H5 / 访客分享可读，无需 PC 登录）。"""
    return {"designer": fetch_designer_info_sync(name=name, store=store)}


@estate_buildings.get("/pm-qualification")
async def get_pm_qualification_public_route(
    employee_id: str = Query(..., alias="employeeId", min_length=1),
    db: AsyncSession = Depends(get_db),
):
    """项目经理资质（H5 / 访客分享可读）。"""
    employee = await EmployeeRepository(db).get(employee_id)
    if employee is None:
        raise HTTPException(status_code=404, detail="员工不存在")
    return {
        "name": employee.name or "",
        "images": list(employee.pm_qualification_images or []),
    }


@estate_buildings.get("/{item_id}/projects")
async def list_building_projects_route(
    item_id: str,
    phase: str = Query(min_length=1, description="设计 | 在建 | 竣工"),
    current_user: User = Depends(get_required_user),
    db: AsyncSession = Depends(get_db),
):
    access = await _roster_access(db, current_user)
    assert_estate_building_allowed(access, item_id)
    return await list_estate_building_projects(db, item_id, phase=phase)


@estate_buildings.get("/{item_id}/sections/{section}")
async def get_building_section(
    item_id: str,
    section: str,
    current_user: User = Depends(get_required_user),
    db: AsyncSession = Depends(get_db),
):
    from yuxi.services.estate_building_section_service import get_estate_building_section

    access = await _roster_access(db, current_user)
    assert_estate_building_allowed(access, item_id)
    try:
        return await get_estate_building_section(db, item_id, section)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail="楼盘不存在") from exc
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@estate_buildings.get("/{item_id}")
async def get_building(
    item_id: str,
    current_user: User = Depends(get_required_user),
    db: AsyncSession = Depends(get_db),
):
    access = await _roster_access(db, current_user)
    assert_estate_building_allowed(access, item_id)
    return await get_estate_building(db, item_id)


@estate_buildings.get("")
async def list_buildings(
    keyword: str | None = Query(default=None),
    city: str | None = Query(default=None),
    district: str | None = Query(default=None),
    attr: str | None = Query(default=None),
    building_type: str | None = Query(default=None, alias="type"),
    link_tab: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(
        default=DEFAULT_ESTATE_LIST_PAGE_SIZE,
        ge=1,
        le=MAX_ESTATE_LIST_PAGE_SIZE,
    ),
    current_user: User = Depends(get_required_user),
    db: AsyncSession = Depends(get_db),
):
    employee = await resolve_employee_for_user(db, current_user)
    branch_region = region_key_from_branch(employee.current_branch if employee else "")
    access = await resolve_estate_roster_access(db, current_user, employee)
    scope_ids = access.building_ids if access.mode == "roster" else None
    try:
        return await list_estate_buildings(
            db,
            keyword,
            city=city,
            district=district,
            attr=attr,
            building_type=building_type,
            link_tab=link_tab,
            branch_region=branch_region or None,
            page=page,
            page_size=page_size,
            allowed_building_ids=scope_ids,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@estate_buildings.post("")
async def create_building(
    payload: EstateBuildingCreate,
    current_user: User = Depends(get_required_user),
    db: AsyncSession = Depends(get_db),
):
    access = await _roster_access(db, current_user)
    if access.mode == "roster":
        raise HTTPException(status_code=403, detail="无权新增楼盘")
    return await create_estate_building(db, current_user, payload)


@estate_buildings.patch("/{item_id}/estate-manager")
async def patch_estate_manager_route(
    item_id: str,
    body: EstateBuildingManagerPatch,
    current_user: User = Depends(get_required_user),
    db: AsyncSession = Depends(get_db),
):
    access = await _roster_access(db, current_user)
    if access.mode == "roster":
        raise HTTPException(status_code=403, detail="无权修改楼盘经理")
    return await patch_estate_building_manager(db, item_id, body)


@estate_buildings.patch("/{item_id}")
async def patch_building(
    item_id: str,
    payload: EstateBuildingPatch,
    current_user: User = Depends(get_required_user),
    db: AsyncSession = Depends(get_db),
):
    access = await _roster_access(db, current_user)
    _require_roster_mutation(access, item_id)
    return await patch_estate_building(db, item_id, payload)


@estate_buildings.delete("/{item_id}")
async def remove_building(
    item_id: str,
    current_user: User = Depends(get_required_user),
    db: AsyncSession = Depends(get_db),
):
    access = await _roster_access(db, current_user)
    if access.mode == "roster":
        raise HTTPException(status_code=403, detail="无权删除楼盘")
    return await delete_estate_building(db, item_id)
