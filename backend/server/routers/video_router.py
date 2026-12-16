from fastapi import APIRouter, Depends, File, Form, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from server.utils.auth_middleware import get_admin_user, get_db, get_mp_context, get_required_user
from yuxi.services.run_queue_service import get_arq_pool
from yuxi.storage.postgres.models_business import User
from yuxi.utils import logger
from yuxi.video import service

video = APIRouter(prefix="/video", tags=["video"])
mp_video = APIRouter(prefix="/mp/video", tags=["mp-video"])


class VideoSettingsUpdate(BaseModel):
    default_prompt: str | None = None
    audio_points: float | None = None
    cover_points: float | None = None
    token_per_point: float | None = None
    cover_model_name: str | None = None
    cover_workspace_id: str | None = None
    cover_api_key: str | None = None
    cover_region: str | None = None


class VideoModelUpdate(BaseModel):
    name: str = ""
    provider: str = "wan"
    model_name: str = "wan3.0-video"
    workspace_id: str = ""
    api_key: str = ""
    region: str = "cn-beijing"
    base_url: str = ""
    point_rates: dict[str, float] = Field(default_factory=dict)
    enabled: bool = True


class VideoTagUpdate(BaseModel):
    group_code: str
    name: str
    prompt_text: str = ""
    enabled: bool = True
    sort_order: int = 0


class VideoAudioUpdate(BaseModel):
    name: str | None = None
    tag_names: list[str] | None = None
    enabled: bool | None = None


class VideoOptionUpdate(BaseModel):
    group_code: str
    value: str
    label: str
    points: float = 0
    enabled: bool = True
    is_default: bool = False
    sort_order: int = 0


class VideoCreateRequest(BaseModel):
    model_id: str = ""
    prompt: str = ""
    image_ids: list[str] = Field(default_factory=list)
    image_roles: dict[str, str] = Field(default_factory=dict)
    tag_ids: list[str] = Field(default_factory=list)
    duration: str | None = None
    aspect: str | None = None
    clarity: str | None = None
    count: str | None = None
    with_audio: bool = False
    audio_id: str | None = None
    cover_title: str = ""
    cover_subtitle: str = ""
    cover_image_id: str | None = None


class PointsAdjustRequest(BaseModel):
    owner_uid: str = "company"
    amount: float
    summary: str = ""


async def _enqueue(job_ids: list[str]) -> None:
    pool = await get_arq_pool()
    for job_id in job_ids:
        await pool.enqueue_job("process_video_submit", job_id, _job_id=f"video-submit:{job_id}")


@video.get("/catalog")
async def catalog(db: AsyncSession = Depends(get_db), current_user: User = Depends(get_required_user)):
    del current_user
    return await service.get_catalog(db)


@video.get("/config")
async def admin_catalog(db: AsyncSession = Depends(get_db), current_user: User = Depends(get_admin_user)):
    del current_user
    return await service.get_catalog(db, include_disabled=True)


@video.put("/config/settings")
async def update_settings(
    payload: VideoSettingsUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_admin_user),
):
    del current_user
    return await service.update_settings(db, payload.model_dump(exclude_unset=True))


@video.post("/config/models")
async def create_model(
    payload: VideoModelUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_admin_user),
):
    del current_user
    return await service.save_model(db, payload.model_dump())


@video.put("/config/models/{model_id}")
async def update_model(
    model_id: str,
    payload: VideoModelUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_admin_user),
):
    del current_user
    return await service.save_model(db, payload.model_dump(), model_id)


@video.post("/config/tags")
async def create_tag(
    payload: VideoTagUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_admin_user),
):
    del current_user
    return await service.save_tag(db, payload.model_dump())


@video.put("/config/tags/{tag_id}")
async def update_tag(
    tag_id: str,
    payload: VideoTagUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_admin_user),
):
    del current_user
    return await service.save_tag(db, payload.model_dump(), tag_id)


@video.post("/config/options")
async def create_option(
    payload: VideoOptionUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_admin_user),
):
    del current_user
    return await service.save_option(db, payload.model_dump())


@video.put("/config/options/{option_id}")
async def update_option(
    option_id: str,
    payload: VideoOptionUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_admin_user),
):
    del current_user
    return await service.save_option(db, payload.model_dump(), option_id)


@video.post("/config/audios")
async def upload_audio(
    name: str = Form(""),
    tag_ids: str = Form(""),
    tag_names: str = Form(""),
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_admin_user),
):
    data = await file.read()
    tags = [item.strip() for item in tag_ids.split(",") if item.strip()]
    names = [item.strip() for item in tag_names.split(",") if item.strip()]
    return await service.create_audio(
        db,
        name=name,
        tag_ids=tags,
        tag_names=names,
        data=data,
        filename=file.filename or "audio.mp3",
        owner_uid=current_user.uid,
    )


@video.put("/config/audios/{audio_id}")
async def update_audio(
    audio_id: str,
    payload: VideoAudioUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_admin_user),
):
    del current_user
    return await service.update_audio(db, audio_id, payload.model_dump())


@video.post("/quote")
async def quote(
    payload: VideoCreateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_required_user),
):
    del current_user
    return await service.quote_request(db, payload.model_dump())


@video.post("/jobs")
async def create_jobs(
    payload: VideoCreateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_required_user),
):
    jobs = await service.create_jobs(db, owner_uid=current_user.uid, payload=payload.model_dump())
    await db.commit()
    try:
        await _enqueue([job["id"] for job in jobs])
    except Exception:
        logger.exception("video jobs saved but queue failed")
        return {"jobs": jobs, "queue_warning": "任务已保存，但排队失败，请稍后重试"}
    cover_warnings = []
    for job in jobs:
        try:
            await service.start_video_cover_job(db, user=current_user, video_job_id=job["id"])
            await db.commit()
        except Exception as exc:
            logger.exception("video cover job failed to start: %s", job["id"])
            message = service.cover_error_message(exc)
            cover_warnings.append(message)
            try:
                await service.apply_cover_job_result(
                    db,
                    video_job_id=job["id"],
                    cover_job_id="",
                    status="failed",
                    error_message=message,
                )
                await db.commit()
            except Exception:
                logger.exception("video cover failure mark failed: %s", job["id"])
    result = {"jobs": await service.list_jobs(db, owner_uid=current_user.uid, status=None)}
    if cover_warnings:
        result["cover_warning"] = cover_warnings[0]
    return result


@video.get("/jobs")
async def jobs(
    status: str | None = None,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_required_user),
):
    owner = None if current_user.role in {"admin", "superadmin"} else current_user.uid
    return {"jobs": await service.list_jobs(db, owner_uid=owner, status=status)}


@video.post("/jobs/{job_id}/regenerate")
async def regenerate_job(
    job_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_required_user),
):
    is_admin = current_user.role in {"admin", "superadmin"}
    jobs = await service.regenerate_job(db, job_id=job_id, actor_uid=current_user.uid, is_admin=is_admin)
    await db.commit()
    try:
        await _enqueue([job["id"] for job in jobs])
    except Exception:
        logger.exception("video regenerate saved but queue failed")
        return {"jobs": jobs, "queue_warning": "任务已保存，但排队失败，请稍后重试"}
    cover_warnings = []
    for job in jobs:
        cover_status = ((job.get("result") or {}).get("cover") or {}).get("status")
        if cover_status == "succeeded":
            continue
        try:
            await service.start_video_cover_job(db, user=current_user, video_job_id=job["id"])
            await db.commit()
        except Exception as exc:
            logger.exception("video cover job failed to start on regenerate: %s", job["id"])
            message = service.cover_error_message(exc)
            cover_warnings.append(message)
            try:
                await service.apply_cover_job_result(
                    db,
                    video_job_id=job["id"],
                    cover_job_id="",
                    status="failed",
                    error_message=message,
                )
                await db.commit()
            except Exception:
                logger.exception("video cover failure mark failed on regenerate: %s", job["id"])
    result = {
        "jobs": await service.list_jobs(
            db,
            owner_uid=None if is_admin else current_user.uid,
            status=None,
        )
    }
    if cover_warnings:
        result["cover_warning"] = cover_warnings[0]
    return result


@video.post("/jobs/{job_id}/cover/regenerate")
async def regenerate_cover(
    job_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_required_user),
):
    from fastapi import HTTPException
    from yuxi.storage.postgres.models_video import VideoJob

    row = await db.get(VideoJob, job_id)
    is_admin = current_user.role in {"admin", "superadmin"}
    if row is None or (not is_admin and row.owner_uid != current_user.uid):
        raise HTTPException(status_code=404, detail="视频任务不存在")
    created = await service.regenerate_video_cover(db, user=current_user, video_job_id=job_id)
    await db.commit()
    return created


@video.post("/jobs/{job_id}/cancel")
async def cancel_job(
    job_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_required_user),
):
    return await service.cancel_job(db, job_id=job_id, owner_uid=current_user.uid)


@video.get("/points")
async def my_points(db: AsyncSession = Depends(get_db), current_user: User = Depends(get_required_user)):
    summary = await service.get_points_summary(db, current_user.uid)
    admin = current_user.role in {"admin", "superadmin"}
    summary["ledger"] = await service.list_ledger(db, owner_uid=None if admin else current_user.uid)
    return summary


@video.post("/points/adjust")
async def adjust_points(
    payload: PointsAdjustRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_admin_user),
):
    return await service.adjust_points(
        db,
        owner_uid=payload.owner_uid or "company",
        amount=payload.amount,
        summary=payload.summary,
        actor_uid=current_user.uid,
    )


async def _mp_user(ctx=Depends(get_mp_context)):
    return ctx.user


@mp_video.get("/catalog")
async def mp_catalog(db: AsyncSession = Depends(get_db), user: User = Depends(_mp_user)):
    del user
    return await service.get_catalog(db)


@mp_video.post("/quote")
async def mp_quote(payload: VideoCreateRequest, db: AsyncSession = Depends(get_db), user: User = Depends(_mp_user)):
    del user
    return await service.quote_request(db, payload.model_dump())


@mp_video.post("/jobs")
async def mp_create_jobs(
    payload: VideoCreateRequest, db: AsyncSession = Depends(get_db), user: User = Depends(_mp_user)
):
    jobs = await service.create_jobs(db, owner_uid=user.uid, payload=payload.model_dump())
    await db.commit()
    try:
        await _enqueue([job["id"] for job in jobs])
    except Exception:
        logger.exception("mp video jobs saved but queue failed")
        return {"jobs": jobs, "queue_warning": "任务已保存，但排队失败，请稍后重试"}
    for job in jobs:
        try:
            await service.start_video_cover_job(db, user=user, video_job_id=job["id"])
            await db.commit()
        except Exception as exc:
            logger.exception("mp video cover job failed to start: %s", job["id"])
            try:
                await service.apply_cover_job_result(
                    db,
                    video_job_id=job["id"],
                    cover_job_id="",
                    status="failed",
                    error_message=service.cover_error_message(exc),
                )
                await db.commit()
            except Exception:
                logger.exception("mp video cover failure mark failed: %s", job["id"])
    return {"jobs": jobs}


@mp_video.get("/jobs")
async def mp_jobs(
    status: str | None = None, db: AsyncSession = Depends(get_db), user: User = Depends(_mp_user)
):
    return {"jobs": await service.list_jobs(db, owner_uid=user.uid, status=status)}


@mp_video.get("/jobs/{job_id}")
async def mp_job(job_id: str, db: AsyncSession = Depends(get_db), user: User = Depends(_mp_user)):
    from fastapi import HTTPException
    from yuxi.storage.postgres.models_video import VideoJob

    row = await db.get(VideoJob, job_id)
    if row is None or row.owner_uid != user.uid:
        raise HTTPException(status_code=404, detail="视频任务不存在")
    return service.with_browser_playback(row.to_dict())


@mp_video.post("/jobs/{job_id}/cancel")
async def mp_cancel_job(job_id: str, db: AsyncSession = Depends(get_db), user: User = Depends(_mp_user)):
    result = await service.cancel_job(db, job_id=job_id, owner_uid=user.uid)
    await db.commit()
    return result


@mp_video.post("/jobs/{job_id}/regenerate")
async def mp_regenerate_job(
    job_id: str, db: AsyncSession = Depends(get_db), user: User = Depends(_mp_user)
):
    jobs = await service.regenerate_job(db, job_id=job_id, actor_uid=user.uid, is_admin=False)
    await db.commit()
    try:
        await _enqueue([job["id"] for job in jobs])
    except Exception:
        logger.exception("mp video regenerate saved but queue failed")
        return {"jobs": jobs, "queue_warning": "任务已保存，但排队失败，请稍后重试"}
    for job in jobs:
        cover_status = ((job.get("result") or {}).get("cover") or {}).get("status")
        if cover_status == "succeeded":
            continue
        try:
            await service.start_video_cover_job(db, user=user, video_job_id=job["id"])
            await db.commit()
        except Exception as exc:
            logger.exception("mp video cover job failed to start on regenerate: %s", job["id"])
            try:
                await service.apply_cover_job_result(
                    db,
                    video_job_id=job["id"],
                    cover_job_id="",
                    status="failed",
                    error_message=service.cover_error_message(exc),
                )
                await db.commit()
            except Exception:
                logger.exception("mp video cover failure mark failed on regenerate: %s", job["id"])
    return {"jobs": await service.list_jobs(db, owner_uid=user.uid, status=None)}


@mp_video.post("/jobs/{job_id}/cover/regenerate")
async def mp_regenerate_cover(
    job_id: str, db: AsyncSession = Depends(get_db), user: User = Depends(_mp_user)
):
    from fastapi import HTTPException
    from yuxi.storage.postgres.models_video import VideoJob

    row = await db.get(VideoJob, job_id)
    if row is None or row.owner_uid != user.uid:
        raise HTTPException(status_code=404, detail="视频任务不存在")
    created = await service.regenerate_video_cover(db, user=user, video_job_id=job_id)
    await db.commit()
    return created


@mp_video.get("/points")
async def mp_points(db: AsyncSession = Depends(get_db), user: User = Depends(_mp_user)):
    summary = await service.get_points_summary(db, user.uid)
    summary["ledger"] = await service.list_ledger(db, owner_uid=user.uid)
    return summary
