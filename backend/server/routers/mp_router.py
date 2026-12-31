from __future__ import annotations

from datetime import date
from typing import Literal
from urllib.parse import quote, urlparse

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile, status
from pydantic import BaseModel, Field
from fastapi.responses import RedirectResponse, Response, StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from server.utils.auth_middleware import get_db, get_mp_context
from server.utils.public_url import request_public_base_url
from yuxi.services.material_library_service import create_material_share
from yuxi.services.material_share_jobs import MaterialShareRequest, accept_material_share
from yuxi.content_cover.ai_cover_prompt_catalog import spec_for_variant
from yuxi.services.ai_cover_prompt_catalog_service import resolve_ai_cover_preview_bytes
from yuxi.services.ai_cover_template_service import list_mp_ai_cover_prompts, stored_cover_preview_bytes
from yuxi.services.personal_materials import folder_counts, list_folder
from yuxi.services.employee_service import resolve_employee_for_user
from yuxi.repositories.employee_repository import EmployeeRepository
from yuxi.services.encyclopedia_recognize_service import create_encyclopedia_share, list_encyclopedia_files
from yuxi.services.admin_platform_bundle_service import (
    AdminPlatformBundleBody,
    ensure_admin_platform_bundle_table,
    get_admin_platform_bundle,
    put_admin_platform_bundle,
    resolve_admin_platform_bundle_get,
    list_unit_gallery_images_from_bundle,
    list_unit_gallery_links_from_bundle,
    list_unit_galleries_from_bundle,
    append_unit_gallery_link_to_bundle,
    update_unit_gallery_link_in_bundle,
)
from yuxi.services.estate_aerial_video_service import (
    list_estate_aerial_videos,
    record_estate_aerial_video_download,
)
from yuxi.services.estate_building_region_sort import region_key_from_branch
from yuxi.services.estate_building_service import (
    get_estate_building,
    list_estate_buildings,
    plan_upload_target,
)
from yuxi.services.estate_public_media import (
    estate_media_absolute_url,
    prepare_admin_platform_bundle_response_for_mp,
    prepare_estate_building_for_mp,
    prepare_estate_building_section_for_mp,
    prepare_estate_buildings_payload_for_mp,
    prepare_unit_gallery_images_for_mp,
)
from yuxi.services.estate_building_section_service import (
    get_estate_building_section,
    normalize_estate_building_section,
)
from yuxi.services.estate_unit_gallery_thumb_service import read_unit_gallery_image_thumbnail
from yuxi.services.estate_project_service import list_estate_building_projects
from yuxi.services.hi_run_designer_service import fetch_designer_info_sync
from yuxi.storage.minio import (
    get_minio_client,
    public_storage_site_path,
    upload_building_news_media_to_minio,
    upload_unit_gallery_media_to_minio,
)
from yuxi.utils.upload_utils import read_upload_with_limit
from yuxi.services.requirement_list_service import (
    MpSharedSubmissionCreate,
    RequirementVisitorSessionCreate,
    ShareMembersPayload,
    SubmissionCreate,
    create_mp_shared_submission,
    create_requirement_visitor_session,
    create_shared_submission,
    create_submission,
    get_submission,
    list_mp_submissions,
    list_share_employees,
    share_submission,
)
from yuxi.storage.postgres.models_content import RequirementListSubmission
from yuxi.services.mp_service import (
    AuthCancelPayload,
    AuthConfirmPayload,
    EmployeeCodePayload,
    MeUpdatePayload,
    MpCompileBriefPayload,
    MpContext,
    MpRunCreatePayload,
    MpRunResumePayload,
    MpRunRetryPayload,
    SmsLoginPayload,
    SmsSendPayload,
    WechatCodePayload,
    WechatPhonePayload,
    add_favorite,
    bind_wechat_phone,
    cancel_login,
    compile_brief,
    confirm_login,
    delete_content,
    delete_mp_gallery_item,
    duplicate_content,
    get_artifact,
    get_form_schema,
    get_me,
    get_me_work_code,
    get_pricing,
    get_run,
    poll_mp_run_events,
    get_task,
    list_contents,
    list_cover_templates,
    list_hycanvas_templates,
    list_mp_galleries,
    list_mp_gallery_items,
    list_mp_viral_assets,
    list_mp_works,
    login_by_sms,
    login_by_employee_code,
    lookup_employee_by_code,
    login_by_wechat_code,
    logout,
    read_cover_file,
    read_cover_template_file,
    read_hycanvas_template_overlay,
    read_hycanvas_template_preview,
    read_mp_gallery_item_file,
    read_mp_gallery_item_thumbnail,
    resolve_mp_gallery_item_thumbnail_url,
    read_mp_work_file,
    remove_favorite,
    resume_run,
    retry_run,
    send_sms_code,
    start_run,
    stream_run_events,
    update_me,
    upload_cover,
    hide_mp_work,
)

mp = APIRouter(prefix="/mp", tags=["mp"])


@mp.post("/auth/employee/lookup")
async def mp_employee_lookup(payload: EmployeeCodePayload, db: AsyncSession = Depends(get_db)):
    return await lookup_employee_by_code(db, payload)


@mp.post("/auth/employee/login")
async def mp_employee_login(payload: EmployeeCodePayload, db: AsyncSession = Depends(get_db)):
    return await login_by_employee_code(db, payload)


@mp.post("/auth/sms/send")
async def mp_send_sms(payload: SmsSendPayload, db: AsyncSession = Depends(get_db)):
    return await send_sms_code(db, payload.phone)


@mp.post("/auth/sms/login")
async def mp_sms_login(payload: SmsLoginPayload, db: AsyncSession = Depends(get_db)):
    return await login_by_sms(db, payload)


@mp.post("/auth/wechat/code")
async def mp_wechat_code(payload: WechatCodePayload):
    return await login_by_wechat_code(payload)


@mp.post("/auth/wechat/phone")
async def mp_wechat_phone(payload: WechatPhonePayload, db: AsyncSession = Depends(get_db)):
    return await bind_wechat_phone(db, payload)


@mp.post("/auth/confirm")
async def mp_confirm(payload: AuthConfirmPayload, db: AsyncSession = Depends(get_db)):
    return await confirm_login(db, payload)


@mp.post("/auth/cancel")
async def mp_cancel(payload: AuthCancelPayload):
    return await cancel_login(payload)


@mp.post("/auth/logout")
async def mp_logout(_ctx: MpContext = Depends(get_mp_context)):
    return await logout()


@mp.get("/me")
async def mp_get_me(
    ctx: MpContext = Depends(get_mp_context),
    db: AsyncSession = Depends(get_db),
):
    return await get_me(db, ctx)


@mp.get("/me/work-code")
async def mp_get_me_work_code(ctx: MpContext = Depends(get_mp_context)):
    return await get_me_work_code(ctx)


@mp.get("/auth/profile")
async def mp_auth_profile(
    ctx: MpContext = Depends(get_mp_context),
    db: AsyncSession = Depends(get_db),
):
    return await get_me(db, ctx)


@mp.patch("/me")
async def mp_update_me(
    payload: MeUpdatePayload,
    ctx: MpContext = Depends(get_mp_context),
    db: AsyncSession = Depends(get_db),
):
    return await update_me(db, ctx, payload)


@mp.get("/content/form-schema")
async def mp_form_schema(
    service_entry: str = Query(...),
    include_hycanvas_templates: bool = Query(True),
    _ctx: MpContext = Depends(get_mp_context),
    db: AsyncSession = Depends(get_db),
):
    return await get_form_schema(db, service_entry, include_hycanvas_templates=include_hycanvas_templates)


@mp.get("/content/pricing")
async def mp_pricing(frame_area: str = Query(...), _ctx: MpContext = Depends(get_mp_context)):
    return await get_pricing(frame_area)


@mp.get("/content/viral-assets")
async def mp_viral_assets(
    content_type_code: str | None = Query(default=None, pattern=r"^CT0[1-8]$"),
    industry_slug: str | None = None,
    ready_only: bool = Query(default=False),
    limit: int = Query(default=100, ge=1, le=100),
    ctx: MpContext = Depends(get_mp_context),
    db: AsyncSession = Depends(get_db),
):
    return await list_mp_viral_assets(
        db,
        ctx,
        industry_slug=industry_slug,
        ready_only=ready_only,
        content_type_code=content_type_code,
        limit=limit,
    )


@mp.get("/content/cover-templates")
async def mp_cover_templates(_ctx: MpContext = Depends(get_mp_context), db: AsyncSession = Depends(get_db)):
    return await list_cover_templates(db)


@mp.get("/content/cover-templates/{cover_pk}/file")
async def mp_cover_template_file(
    cover_pk: str,
    _ctx: MpContext = Depends(get_mp_context),
    db: AsyncSession = Depends(get_db),
):
    data, content_type, file_name = await read_cover_template_file(db, cover_pk)
    return Response(
        content=data,
        media_type=content_type,
        headers={"Content-Disposition": f'inline; filename="{file_name}"'},
    )


@mp.get("/content/hycanvas-templates")
async def mp_hycanvas_templates(_ctx: MpContext = Depends(get_mp_context)):
    return await list_hycanvas_templates()


@mp.get("/content/hycanvas-templates/{template_id}/preview")
async def mp_hycanvas_template_preview(
    template_id: str,
    _ctx: MpContext = Depends(get_mp_context),
):
    data, content_type = await read_hycanvas_template_preview(template_id)
    return Response(content=data, media_type=content_type)


@mp.get("/content/hycanvas-templates/{template_id}/overlay")
async def mp_hycanvas_template_overlay(
    template_id: str,
    _ctx: MpContext = Depends(get_mp_context),
):
    data, content_type = await read_hycanvas_template_overlay(template_id)
    return Response(content=data, media_type=content_type)


@mp.get("/content/galleries")
async def mp_galleries(
    scope: Literal["private", "enterprise"] | None = Query(None),
    rough_only: bool = Query(False),
    ctx: MpContext = Depends(get_mp_context),
    db: AsyncSession = Depends(get_db),
):
    return await list_mp_galleries(db, ctx, scope=scope, rough_only=rough_only)


@mp.get("/content/gallery-items")
async def mp_gallery_items(
    category: str = Query(...),
    scope: Literal["private", "enterprise"] | None = Query(None),
    include_descendants: bool = Query(False),
    page: int = Query(1, ge=1),
    page_size: int = Query(30, ge=1, le=100),
    date_from: date | None = Query(None),
    date_to: date | None = Query(None),
    ctx: MpContext = Depends(get_mp_context),
    db: AsyncSession = Depends(get_db),
):
    return await list_mp_gallery_items(
        db,
        ctx,
        category,
        scope=scope,
        include_descendants=include_descendants,
        page=page,
        page_size=page_size,
        date_from=date_from,
        date_to=date_to,
    )


@mp.get("/content/my-materials/folders")
async def mp_my_material_folders(
    ctx: MpContext = Depends(get_mp_context),
    db: AsyncSession = Depends(get_db),
):
    return {"folders": await folder_counts(db, ctx.user)}


@mp.get("/content/my-materials/{folder}")
async def mp_my_material_items(
    folder: str,
    page: int = Query(1, ge=1),
    page_size: int = Query(30, ge=1, le=100),
    date_from: date | None = Query(None),
    date_to: date | None = Query(None),
    ctx: MpContext = Depends(get_mp_context),
    db: AsyncSession = Depends(get_db),
):
    return await list_folder(db, ctx.user, folder, page=page, page_size=page_size, date_from=date_from, date_to=date_to)


@mp.get("/content/gallery-items/{item_id}/file")
async def mp_gallery_item_file(
    item_id: str,
    ctx: MpContext = Depends(get_mp_context),
    db: AsyncSession = Depends(get_db),
):
    data, content_type, file_name = await read_mp_gallery_item_file(db, ctx, item_id)
    return Response(
        content=data,
        media_type=content_type,
        headers={"Content-Disposition": f"inline; filename*=UTF-8''{quote(file_name, safe='')}"},
    )


@mp.get("/content/gallery-items/{item_id}/thumbnail")
async def mp_gallery_item_thumbnail(
    item_id: str,
    ctx: MpContext = Depends(get_mp_context),
    db: AsyncSession = Depends(get_db),
):
    redirect_url = await resolve_mp_gallery_item_thumbnail_url(db, ctx, item_id)
    if redirect_url:
        return RedirectResponse(
            redirect_url,
            status_code=302,
            headers={"Cache-Control": "private, max-age=300"},
        )
    data = await read_mp_gallery_item_thumbnail(db, ctx, item_id)
    return Response(
        content=data,
        media_type="image/webp",
        headers={"Cache-Control": "private, max-age=86400"},
    )


@mp.delete("/content/gallery-items/{item_id}")
async def mp_delete_gallery_item(
    item_id: str,
    ctx: MpContext = Depends(get_mp_context),
    db: AsyncSession = Depends(get_db),
):
    return await delete_mp_gallery_item(db, ctx, item_id)


@mp.get("/image/works")
async def mp_works(
    page: int = Query(1, ge=1),
    page_size: int = Query(24, ge=1, le=100),
    ctx: MpContext = Depends(get_mp_context),
    db: AsyncSession = Depends(get_db),
):
    return await list_mp_works(db, ctx, page=page, page_size=page_size)


@mp.get("/image/works/{asset_id}/file")
async def mp_work_file(
    asset_id: str,
    ctx: MpContext = Depends(get_mp_context),
    db: AsyncSession = Depends(get_db),
):
    data, content_type, file_name = await read_mp_work_file(db, ctx, asset_id)
    return Response(
        content=data, media_type=content_type, headers={"Content-Disposition": f'inline; filename="{file_name}"'}
    )


@mp.delete("/image/works/{asset_id}")
async def mp_hide_work(
    asset_id: str,
    ctx: MpContext = Depends(get_mp_context),
    db: AsyncSession = Depends(get_db),
):
    return await hide_mp_work(db, ctx, asset_id)


@mp.post("/share/cases", status_code=status.HTTP_201_CREATED)
async def mp_create_material_share(
    payload: MaterialShareRequest,
    request: Request,
    ctx: MpContext = Depends(get_mp_context),
    db: AsyncSession = Depends(get_db),
):
    if payload.request_token:
        return await accept_material_share(db, ctx.user, payload, ctx.employee)
    return await create_material_share(
        db,
        ctx.user,
        payload,
        public_base_url=request_public_base_url(request),
        sharer_employee=ctx.employee,
        source_platform="mp",
    )


@mp.post("/content/uploads/cover")
async def mp_upload_cover(
    file: UploadFile = File(...),
    category: str = Form("uncategorized"),
    design_style: str | None = Form(None),
    folder: Literal["rough", "uploads"] = Form("uploads"),
    scope: Literal["private", "enterprise"] = Form("private"),
    ctx: MpContext = Depends(get_mp_context),
    db: AsyncSession = Depends(get_db),
):
    return await upload_cover(db, ctx, file, category=category, design_style=design_style, folder=folder, scope=scope)


@mp.get("/content/covers/{asset_id}/file")
async def mp_cover_file(
    asset_id: str,
    ctx: MpContext = Depends(get_mp_context),
    db: AsyncSession = Depends(get_db),
):
    data, content_type, file_name = await read_cover_file(db, ctx, asset_id)
    return Response(
        content=data,
        media_type=content_type,
        headers={"Content-Disposition": f'inline; filename="{file_name}"'},
    )


@mp.get("/content/ai-cover-prompts")
async def mp_ai_cover_prompts(
    content_type_code: str = Query(default=""),
    content_type_name: str = Query(default=""),
    _ctx: MpContext = Depends(get_mp_context),
    db: AsyncSession = Depends(get_db),
):
    return await list_mp_ai_cover_prompts(
        db,
        content_type_code=content_type_code,
        content_type_name=content_type_name,
    )


@mp.get("/content/ai-cover-prompts/{variant}/preview.png")
async def mp_ai_cover_prompt_preview(
    variant: str,
    content_type_code: str = Query(default=""),
    content_type_name: str = Query(default=""),
    db: AsyncSession = Depends(get_db),
):
    custom = await stored_cover_preview_bytes(db, variant)
    if custom:
        content, media_type = custom
        return Response(content=content, media_type=media_type)
    resolved = await resolve_ai_cover_preview_bytes(
        variant,
        content_type_code=content_type_code,
        content_type_name=content_type_name,
    )
    if resolved:
        content, media_type = resolved
        return Response(content=content, media_type=media_type)
    spec = spec_for_variant(variant, content_type_code=content_type_code, content_type_name=content_type_name)
    if spec and spec.fallback_preview_path:
        return RedirectResponse(spec.fallback_preview_path, status_code=307)
    return Response(status_code=status.HTTP_404_NOT_FOUND)


@mp.post("/content/compile-brief")
async def mp_compile_brief(
    payload: MpCompileBriefPayload,
    ctx: MpContext = Depends(get_mp_context),
    db: AsyncSession = Depends(get_db),
):
    return await compile_brief(db, ctx, payload)


@mp.get("/content/tasks/{task_id}")
async def mp_get_task(
    task_id: str,
    ctx: MpContext = Depends(get_mp_context),
    db: AsyncSession = Depends(get_db),
):
    return await get_task(db, ctx, task_id)


@mp.post("/content/tasks/{task_id}/runs")
async def mp_start_run(
    task_id: str,
    payload: MpRunCreatePayload,
    ctx: MpContext = Depends(get_mp_context),
    db: AsyncSession = Depends(get_db),
):
    return await start_run(db, ctx, task_id, payload)


@mp.get("/content/runs/{run_id}")
async def mp_get_run(
    run_id: str,
    ctx: MpContext = Depends(get_mp_context),
    db: AsyncSession = Depends(get_db),
):
    return await get_run(db, ctx, run_id)


@mp.get("/content/runs/{run_id}/events")
async def mp_run_events(
    run_id: str,
    after_seq: str = Query(default="0-0"),
    ctx: MpContext = Depends(get_mp_context),
):
    return StreamingResponse(
        stream_run_events(run_id, after_seq, ctx),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@mp.get("/content/runs/{run_id}/events-poll")
async def mp_run_events_poll(
    run_id: str,
    after_seq: str = Query(default="0-0"),
    ctx: MpContext = Depends(get_mp_context),
    db: AsyncSession = Depends(get_db),
):
    return await poll_mp_run_events(db, ctx, run_id, after_seq=after_seq)


@mp.post("/content/runs/{run_id}/resume")
async def mp_resume_run(
    run_id: str,
    payload: MpRunResumePayload,
    ctx: MpContext = Depends(get_mp_context),
    db: AsyncSession = Depends(get_db),
):
    return await resume_run(db, ctx, run_id, payload)


@mp.post("/content/runs/{run_id}/retry")
async def mp_retry_run(
    run_id: str,
    payload: MpRunRetryPayload,
    ctx: MpContext = Depends(get_mp_context),
    db: AsyncSession = Depends(get_db),
):
    return await retry_run(db, ctx, run_id, payload)


@mp.get("/content/tasks/{task_id}/artifact")
async def mp_get_artifact(
    task_id: str,
    ctx: MpContext = Depends(get_mp_context),
    db: AsyncSession = Depends(get_db),
):
    return await get_artifact(db, ctx, task_id)


@mp.get("/contents")
async def mp_list_contents(
    service_entry: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    ctx: MpContext = Depends(get_mp_context),
    db: AsyncSession = Depends(get_db),
):
    return await list_contents(db, ctx, service_entry=service_entry, page=page, page_size=page_size)


@mp.post("/contents/{task_id}/favorite")
async def mp_add_favorite(
    task_id: str,
    ctx: MpContext = Depends(get_mp_context),
    db: AsyncSession = Depends(get_db),
):
    return await add_favorite(db, ctx, task_id)


@mp.delete("/contents/{task_id}/favorite")
async def mp_remove_favorite(
    task_id: str,
    ctx: MpContext = Depends(get_mp_context),
    db: AsyncSession = Depends(get_db),
):
    return await remove_favorite(db, ctx, task_id)


@mp.post("/contents/{task_id}/duplicate")
async def mp_duplicate_content(
    task_id: str,
    ctx: MpContext = Depends(get_mp_context),
    db: AsyncSession = Depends(get_db),
):
    return await duplicate_content(db, ctx, task_id)


@mp.delete("/contents/{task_id}")
async def mp_delete_content(
    task_id: str,
    ctx: MpContext = Depends(get_mp_context),
    db: AsyncSession = Depends(get_db),
):
    return await delete_content(db, ctx, task_id)


@mp.get("/requirement-lists/share-employees")
async def mp_requirement_list_share_employees(
    keyword: str = Query(default="", max_length=64),
    _ctx: MpContext = Depends(get_mp_context),
    db: AsyncSession = Depends(get_db),
):
    return await list_share_employees(db, keyword=keyword)


@mp.get("/employees/{employee_id}/pm-qualification")
async def mp_get_pm_qualification(
    employee_id: str,
    db: AsyncSession = Depends(get_db),
):
    """项目经理资质证书图（访客分享可读，无需小程序登录）。"""
    employee = await EmployeeRepository(db).get(employee_id)
    if employee is None:
        raise HTTPException(status_code=404, detail="员工不存在")
    return {
        "name": employee.name or "",
        "images": list(employee.pm_qualification_images or []),
    }


@mp.post("/requirement-lists/{submission_id}/share")
async def mp_requirement_list_share(
    submission_id: str,
    payload: ShareMembersPayload,
    ctx: MpContext = Depends(get_mp_context),
    db: AsyncSession = Depends(get_db),
):
    return await share_submission(db, ctx.user, submission_id, payload)


@mp.get("/requirement-lists")
async def mp_requirement_lists(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=50),
    keyword: str = Query(default="", max_length=80),
    ctx: MpContext = Depends(get_mp_context),
    db: AsyncSession = Depends(get_db),
):
    return await list_mp_submissions(db, ctx.user, page=page, page_size=page_size, keyword=keyword)


@mp.post("/requirement-lists")
async def mp_requirement_list_create(
    payload: SubmissionCreate,
    ctx: MpContext = Depends(get_mp_context),
    db: AsyncSession = Depends(get_db),
):
    return await create_submission(db, ctx.user, payload)


@mp.post("/requirement-lists/visitor-sessions")
async def mp_requirement_list_visitor_session(
    payload: RequirementVisitorSessionCreate,
    db: AsyncSession = Depends(get_db),
):
    return await create_requirement_visitor_session(db, payload)


@mp.post("/requirement-lists/public")
async def mp_requirement_list_public_create(
    payload: MpSharedSubmissionCreate,
    db: AsyncSession = Depends(get_db),
):
    return await create_mp_shared_submission(db, payload)


@mp.get("/requirement-lists/{submission_id}")
async def mp_requirement_list_detail(
    submission_id: str,
    ctx: MpContext = Depends(get_mp_context),
    db: AsyncSession = Depends(get_db),
):
    return await get_submission(db, submission_id, ctx.user)


class MpEncyclopediaShareBody(BaseModel):
    title: str = ""
    parts: list = Field(default_factory=list)
    sheets: list = Field(default_factory=list)


@mp.get("/admin-platform/unit-gallery-images")
async def mp_list_unit_gallery_images(
    request: Request,
    folder_id: str = Query(..., alias="folderId"),
    _ctx: MpContext = Depends(get_mp_context),
    db: AsyncSession = Depends(get_db),
):
    """户型图库文件夹内图片（服务端 bundle，与 PC 同源）。"""
    await ensure_admin_platform_bundle_table(db)
    images = await list_unit_gallery_images_from_bundle(db, folder_id)
    public_base = request_public_base_url(request)
    return {"images": prepare_unit_gallery_images_for_mp(images, public_base)}


@mp.get("/admin-platform/unit-gallery-images/{image_id}/thumbnail")
async def mp_unit_gallery_image_thumbnail(
    image_id: str,
    _ctx: MpContext = Depends(get_mp_context),
    db: AsyncSession = Depends(get_db),
):
    """户型图库网格缩略图（WebP），点开预览仍用接口返回的 ``url`` 原图。"""
    del _ctx
    await ensure_admin_platform_bundle_table(db)
    try:
        data = await read_unit_gallery_image_thumbnail(db, image_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail="图片不存在") from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="原图文件缺失") from exc
    return Response(
        content=data,
        media_type="image/webp",
        headers={"Cache-Control": "private, max-age=86400"},
    )


@mp.get("/admin-platform/unit-gallery-links")
async def mp_list_unit_gallery_links(
    folder_id: str = Query(..., alias="folderId"),
    _ctx: MpContext = Depends(get_mp_context),
    db: AsyncSession = Depends(get_db),
):
    del _ctx
    await ensure_admin_platform_bundle_table(db)
    links = await list_unit_gallery_links_from_bundle(db, folder_id)
    return {"links": links}


class UnitGalleryLinkBody(BaseModel):
    folder_id: str = Field(min_length=1, alias="folderId")
    building_id: str = Field(min_length=1, alias="buildingId")
    material_type: str = Field(default="毛坯图", max_length=32, alias="materialType")
    design_style: str = Field(default="", max_length=64, alias="designStyle")
    remark: str = Field(default="", max_length=200)
    url: str = Field(min_length=1, max_length=500)

    model_config = {"populate_by_name": True}


@mp.post("/admin-platform/unit-gallery-links")
async def mp_create_unit_gallery_link(
    body: UnitGalleryLinkBody,
    ctx: MpContext = Depends(get_mp_context),
    db: AsyncSession = Depends(get_db),
):
    """新增户型图库外链，写入 bundle（与 PC localStorage + 同步同源）。"""
    await ensure_admin_platform_bundle_table(db)
    user = getattr(ctx, "user", None)
    uploader = (getattr(user, "username", None) or getattr(user, "name", None) or "")[:80]
    try:
        return await append_unit_gallery_link_to_bundle(
            db,
            folder_id=body.folder_id,
            building_id=body.building_id,
            material_type=body.material_type,
            design_style=body.design_style,
            remark=body.remark,
            url=body.url,
            uploader=uploader or "小程序用户",
            updated_by=str(getattr(user, "uid", "") or ""),
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


class UnitGalleryLinkUpdateBody(BaseModel):
    folder_id: str = Field(min_length=1, alias="folderId")
    material_type: str = Field(default="毛坯图", max_length=32, alias="materialType")
    design_style: str = Field(default="", max_length=64, alias="designStyle")
    remark: str = Field(default="", max_length=200)
    url: str = Field(min_length=1, max_length=500)

    model_config = {"populate_by_name": True}


@mp.put("/admin-platform/unit-gallery-links/{link_id}")
async def mp_update_unit_gallery_link(
    link_id: str,
    body: UnitGalleryLinkUpdateBody,
    ctx: MpContext = Depends(get_mp_context),
    db: AsyncSession = Depends(get_db),
):
    await ensure_admin_platform_bundle_table(db)
    user = getattr(ctx, "user", None)
    try:
        return await update_unit_gallery_link_in_bundle(
            db,
            link_id=link_id,
            folder_id=body.folder_id,
            material_type=body.material_type,
            design_style=body.design_style,
            remark=body.remark,
            url=body.url,
            updated_by=str(getattr(user, "uid", "") or ""),
        )
    except ValueError as exc:
        msg = str(exc)
        status = 404 if "不存在" in msg else 422
        raise HTTPException(status_code=status, detail=msg) from exc


@mp.get("/estate-buildings/{building_id}/aerial-videos")
async def mp_list_aerial_videos(
    request: Request,
    building_id: str,
    _ctx: MpContext = Depends(get_mp_context),
    db: AsyncSession = Depends(get_db),
):
    del _ctx
    videos = await list_estate_aerial_videos(db, building_id)
    base = request_public_base_url(request)
    prepared = []
    for row in videos:
        if not isinstance(row, dict):
            continue
        ent = dict(row)
        url = ent.get("url")
        if isinstance(url, str) and url.strip():
            ent["url"] = estate_media_absolute_url(url, base)
        prepared.append(ent)
    return {"videos": prepared}


@mp.post("/estate-buildings/{building_id}/aerial-videos/{video_id}/download")
async def mp_record_aerial_video_download(
    building_id: str,
    video_id: str,
    ctx: MpContext = Depends(get_mp_context),
    db: AsyncSession = Depends(get_db),
):
    await record_estate_aerial_video_download(
        db,
        uid=str(ctx.user.uid),
        building_id=building_id,
        video_id=video_id,
    )
    await db.commit()
    return {"ok": True}


@mp.get("/estate-buildings/{building_id}/unit-galleries")
async def mp_list_unit_galleries(
    building_id: str,
    unit_id: str | None = Query(default=None, alias="unitId"),
    _ctx: MpContext = Depends(get_mp_context),
    db: AsyncSession = Depends(get_db),
):
    del _ctx
    await ensure_admin_platform_bundle_table(db)
    folders = await list_unit_galleries_from_bundle(db, building_id, unit_id=unit_id)
    return {"folders": folders}


@mp.get("/admin-platform/bundle")
async def mp_get_admin_platform_bundle(
    request: Request,
    response: Response,
    scope: Literal["full", "light"] = Query(default="light"),
    building_id: str | None = Query(default=None, alias="buildingId"),
    _ctx: MpContext = Depends(get_mp_context),
    db: AsyncSession = Depends(get_db),
):
    """与 PC 浏览器 localStorage 同源的管理平台数据集（动态、方案、扫楼等）。"""
    del _ctx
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
    prepared = prepare_admin_platform_bundle_response_for_mp(body, request_public_base_url(request))
    prepared["etag"] = body.get("etag")
    response.headers.update(headers)
    return prepared


@mp.put("/admin-platform/bundle")
async def mp_put_admin_platform_bundle(
    body: AdminPlatformBundleBody,
    ctx: MpContext = Depends(get_mp_context),
    db: AsyncSession = Depends(get_db),
):
    """小程序新增动态、方案、扫楼后写回，与 PC 合并为同一份。"""
    await ensure_admin_platform_bundle_table(db)
    user = getattr(ctx, "user", None)
    updated_by = str(getattr(user, "uid", "") or getattr(user, "id", "") or "")
    try:
        return await put_admin_platform_bundle(
            db,
            body.bundle,
            updated_by=updated_by,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@mp.post("/estate-buildings/building-news-images/upload")
async def mp_upload_building_news_image(
    request: Request,
    file: UploadFile = File(...),
    ctx: MpContext = Depends(get_mp_context),
):
    """楼盘动态配图：写入 OSS/MinIO public，返回 /public/... 路径。"""
    del ctx
    try:
        media_url, media_type = await upload_building_news_media_to_minio(file)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    public_path = public_storage_site_path(media_url)
    absolute = estate_media_absolute_url(public_path, request_public_base_url(request))
    return {"success": True, "image_url": absolute, "url": absolute, "mediaType": media_type}


@mp.post("/estate-buildings/unit-gallery-images/upload")
async def mp_upload_unit_gallery_image(
    request: Request,
    file: UploadFile = File(...),
    ctx: MpContext = Depends(get_mp_context),
):
    """户型图库上传图片或视频：写入 MinIO public 桶，返回 /public/... 路径。"""
    del ctx
    try:
        media_url, media_type = await upload_unit_gallery_media_to_minio(file)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    public_path = public_storage_site_path(media_url)
    absolute = estate_media_absolute_url(public_path, request_public_base_url(request))
    return {"success": True, "image_url": absolute, "url": absolute, "mediaType": media_type}


_MP_PLAN_FILE_MAX_BYTES = 300 * 1024 * 1024


@mp.post("/estate-buildings/plan-files/upload")
async def mp_upload_plan_file(
    request: Request,
    file: UploadFile = File(...),
    ctx: MpContext = Depends(get_mp_context),
):
    """前期产品附件：与 PC `/api/estate-buildings/admin-platform/plan-files` 同源存储。"""
    del ctx
    try:
        name, object_name, content_type = plan_upload_target(file.filename or "")
        data = await read_upload_with_limit(
            file,
            max_size_bytes=_MP_PLAN_FILE_MAX_BYTES,
            too_large_message="文件不能超过 300MB",
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    if not data:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="文件是空的")
    await get_minio_client().aupload_file("public", object_name, data, content_type=content_type)
    relative = f"/public/{object_name}"
    absolute = estate_media_absolute_url(relative, request_public_base_url(request))
    return {"name": name, "url": absolute}


@mp.get("/estate-buildings")
async def mp_list_estate_buildings(
    request: Request,
    keyword: str | None = Query(default=None),
    city: str | None = Query(default=None),
    district: str | None = Query(default=None),
    attr: str | None = Query(default=None),
    building_type: str | None = Query(default=None, alias="type"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    ctx: MpContext = Depends(get_mp_context),
    db: AsyncSession = Depends(get_db),
):
    """小程序与 PC 同源楼盘列表（PostgreSQL estate_buildings）。"""
    branch_region = region_key_from_branch(ctx.employee.current_branch or "")
    payload = await list_estate_buildings(
        db,
        keyword,
        city=city,
        district=district,
        attr=attr,
        building_type=building_type,
        branch_region=branch_region or None,
        page=page,
        page_size=page_size,
    )
    return prepare_estate_buildings_payload_for_mp(payload, request_public_base_url(request))


@mp.get("/estate-buildings/designer-info")
async def mp_get_designer_info(
    name: str = Query(min_length=1),
    store: str = Query(default=""),
):
    """设计师资料（鸿扬 designer/info 代理）。小程序页面未必带 JWT，服务端持 API Key，免登录。"""
    return {"designer": fetch_designer_info_sync(name=name, store=store)}


@mp.get("/estate-buildings/{item_id}")
async def mp_get_estate_building(
    item_id: str,
    request: Request,
    _ctx: MpContext = Depends(get_mp_context),
    db: AsyncSession = Depends(get_db),
):
    payload = await get_estate_building(db, item_id)
    building = payload.get("building")
    if isinstance(building, dict):
        payload["building"] = prepare_estate_building_for_mp(
            building,
            request_public_base_url(request),
        )
    return payload


@mp.get("/estate-buildings/{item_id}/sections/{section}")
async def mp_get_estate_building_section(
    item_id: str,
    section: str,
    request: Request,
    _ctx: MpContext = Depends(get_mp_context),
    db: AsyncSession = Depends(get_db),
):
    """按页签拆分楼盘数据；旧版仍用 ``GET .../{item_id}`` 全量接口。"""
    del _ctx
    normalized = normalize_estate_building_section(section)
    if not normalized:
        raise HTTPException(status_code=404, detail="未知页签")
    try:
        payload = await get_estate_building_section(db, item_id, section)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail="楼盘不存在") from exc
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    public_base = request_public_base_url(request)
    return prepare_estate_building_section_for_mp(payload, normalized, public_base)


@mp.get("/estate-buildings/{item_id}/projects")
async def mp_list_estate_building_projects_route(
    item_id: str,
    phase: str = Query(min_length=1, description="设计 | 在建 | 竣工"),
    _ctx: MpContext = Depends(get_mp_context),
    db: AsyncSession = Depends(get_db),
):
    """小程序楼盘设计/在建/竣工项目列表，与 PC GET /api/estate-buildings/{id}/projects 同源。"""
    return await list_estate_building_projects(db, item_id, phase=phase)


@mp.get("/encyclopedia/files")
async def mp_encyclopedia_list_files(
    _ctx: MpContext = Depends(get_mp_context),
    db: AsyncSession = Depends(get_db),
):
    """小程序与 PC 同源百科文件列表（使用 MP JWT）。"""
    return await list_encyclopedia_files(db)


@mp.post("/encyclopedia/shares")
async def mp_encyclopedia_create_share(
    body: MpEncyclopediaShareBody,
    ctx: MpContext = Depends(get_mp_context),
    db: AsyncSession = Depends(get_db),
):
    try:
        return await create_encyclopedia_share(db, ctx.user, body.title, body.parts, body.sheets)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
