from fastapi import APIRouter, Depends, File, Form, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from server.utils.auth_middleware import get_admin_user, get_db, get_mp_context, get_required_user
from yuxi.services.run_queue_service import get_arq_pool
from yuxi.storage.postgres.models_business import User
from yuxi.utils import logger
from yuxi.video import service
from yuxi.video import talking
from yuxi.video import talking_prompts
from yuxi.video import own_voice

video = APIRouter(prefix="/video", tags=["video"])
mp_video = APIRouter(prefix="/mp/video", tags=["mp-video"])


class VideoSettingsUpdate(BaseModel):
    default_prompt: str | None = None
    subtitle_prompt: str | None = None
    subtitle_style: str | None = None
    subtitle_style_enabled: dict[str, bool] | None = None
    audio_points: float | None = None
    cover_points: float | None = None
    own_voice_enabled: bool | None = None
    subtitle_switch_enabled: bool | None = None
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


class VideoTagComboUpdate(BaseModel):
    name: str
    tag_ids: list[str] = Field(default_factory=list)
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
    combo_id: str = ""
    duration: str | None = None
    aspect: str | None = None
    clarity: str | None = None
    count: str | None = None
    with_audio: bool = False
    audio_mode: str | None = None  # auto=模型配乐；library=选曲混音
    audio_id: str | None = None
    cover_title: str = ""
    cover_subtitle: str = ""
    cover_image_id: str | None = None
    with_cover: bool = True
    subtitle_enabled: bool | None = None
    subtitle_text: str = ""
    subtitle_lines: list[str] = Field(default_factory=list)


class SubtitleRecognizeRequest(BaseModel):
    image_ids: list[str] = Field(default_factory=list)
    image_roles: dict[str, str] = Field(default_factory=dict)
    cover_image_id: str | None = None
    duration: str | None = None


class TalkingNarrationRequest(BaseModel):
    image_ids: list[str] = Field(default_factory=list)
    duration: str | int = 15
    requirements: str = ""
    use_likeness: bool = False
    use_own_voice: bool = False


class TalkingScriptRequest(BaseModel):
    narration: str = ""
    use_likeness: bool = False
    use_own_voice: bool = False
    duration: str | int = 15
    image_count: int = 1
    tag_ids: list[str] = Field(default_factory=list)


class TalkingJobRequest(BaseModel):
    image_ids: list[str] = Field(default_factory=list)
    portrait_image_id: str = ""
    use_likeness: bool = False
    consented: bool = False
    requirements: str = ""
    narration: str = ""
    script: str = ""
    duration: str | int = 15
    clarity: str = ""
    subtitle_enabled: bool = False
    spaces: list[str] = Field(default_factory=list)
    with_cover: bool = False
    cover_title: str = ""
    cover_subtitle: str = ""
    cover_image_id: str = ""
    use_own_voice: bool = False
    own_voice_id: str = ""
    tag_ids: list[str] = Field(default_factory=list)


class TalkingPromptUpdate(BaseModel):
    presence: str
    name: str
    narration_prompt: str = ""
    script_prompt: str = ""
    video_prompt: str = ""
    enabled: bool = True
    sort_order: int = 0


class PointsAdjustRequest(BaseModel):
    owner_uid: str = "company"
    amount: float
    summary: str = ""


async def _enqueue(job_ids: list[str]) -> None:
    pool = await get_arq_pool()
    for job_id in job_ids:
        await pool.enqueue_job("process_video_submit", job_id, _job_id=f"video-submit:{job_id}")


async def _enqueue_talking_prepare(job_ids: list[str]) -> None:
    pool = await get_arq_pool()
    for job_id in job_ids:
        await pool.enqueue_job("process_talking_prepare", job_id, _job_id=f"talking-prepare:{job_id}")


async def _start_talking_cover(db: AsyncSession, user: User, job: dict) -> str | None:
    if not service.job_wants_cover(job):
        return None
    try:
        await service.start_video_cover_job(db, user=user, video_job_id=job["id"])
        await db.commit()
    except Exception as exc:
        logger.exception("talking cover job failed to start: %s", job["id"])
        message = service.cover_error_message(exc)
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
            logger.exception("talking cover failure mark failed: %s", job["id"])
        return message
    return None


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


@video.post("/config/tag-combos")
async def create_tag_combo(
    payload: VideoTagComboUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_admin_user),
):
    del current_user
    return await service.save_tag_combo(db, payload.model_dump())


@video.put("/config/tag-combos/{combo_id}")
async def update_tag_combo(
    combo_id: str,
    payload: VideoTagComboUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_admin_user),
):
    del current_user
    return await service.save_tag_combo(db, payload.model_dump(), combo_id)


@video.delete("/config/tag-combos/{combo_id}")
async def remove_tag_combo(
    combo_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_admin_user),
):
    del current_user
    await service.delete_tag_combo(db, combo_id)
    return {"ok": True}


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


@video.get("/config/talking-prompts")
async def list_talking_prompt_templates(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_admin_user),
):
    del current_user
    return {"items": await talking_prompts.list_talking_prompts(db)}


@video.post("/config/talking-prompts")
async def create_talking_prompt_template(
    payload: TalkingPromptUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_admin_user),
):
    del current_user
    return await talking_prompts.save_talking_prompt(db, payload.model_dump())


@video.put("/config/talking-prompts/{prompt_id}")
async def update_talking_prompt_template(
    prompt_id: str,
    payload: TalkingPromptUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_admin_user),
):
    del current_user
    return await talking_prompts.save_talking_prompt(db, payload.model_dump(), prompt_id)


@video.delete("/config/talking-prompts/{prompt_id}")
async def delete_talking_prompt_template(
    prompt_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_admin_user),
):
    del current_user
    await talking_prompts.delete_talking_prompt(db, prompt_id)
    return {"ok": True}


@video.post("/config/talking-prompts/{prompt_id}/example")
async def upload_talking_prompt_example(
    prompt_id: str,
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_admin_user),
):
    del current_user
    data = await file.read()
    return await talking_prompts.upload_talking_example(
        db,
        prompt_id,
        data=data,
        filename=file.filename or "example.mp4",
        content_type=file.content_type or "video/mp4",
    )


@video.post("/quote")
async def quote(
    payload: VideoCreateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_required_user),
):
    del current_user
    return await service.quote_request(db, payload.model_dump())


@video.post("/subtitles/recognize")
async def recognize_subtitle(
    payload: SubtitleRecognizeRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_required_user),
):
    return await service.recognize_video_subtitle(db, owner_uid=current_user.uid, payload=payload.model_dump())


def _talking_owner(current_user: User) -> str | None:
    return None if current_user.role in {"admin", "superadmin"} else current_user.uid


@video.get("/talking/voices")
async def talking_voices(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_required_user),
):
    return {"items": await own_voice.list_user_voices(db, owner_uid=current_user.uid)}


@video.post("/talking/voices")
async def upload_talking_voice(
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_required_user),
):
    data = await file.read()
    item = await own_voice.save_user_voice(
        db,
        owner_uid=current_user.uid,
        data=data,
        filename=file.filename or "voice.mp3",
    )
    await db.commit()
    return item


@video.delete("/talking/voices/{voice_id}")
async def delete_talking_voice(
    voice_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_required_user),
):
    await own_voice.delete_user_voice(db, owner_uid=current_user.uid, voice_pk=voice_id)
    await db.commit()
    return {"ok": True}


@video.post("/talking/narration")
async def talking_narration(
    payload: TalkingNarrationRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_required_user),
):
    return await talking.create_narration(db, owner_uid=current_user.uid, payload=payload.model_dump())


@video.post("/talking/script")
async def talking_script(
    payload: TalkingScriptRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_required_user),
):
    del current_user
    return await talking.create_script(db, payload.model_dump())


@video.post("/talking/jobs")
async def create_talking_jobs(
    payload: TalkingJobRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_required_user),
):
    job = await talking.create_talking_job(db, owner_uid=current_user.uid, payload=payload.model_dump())
    await db.commit()
    try:
        await _enqueue([job["id"]])
    except Exception:
        logger.exception("talking job saved but queue failed")
        return {"job": job, "queue_warning": "任务已保存，但排队失败，请稍后重试"}
    cover_warning = await _start_talking_cover(db, current_user, job)
    if cover_warning:
        return {"job": job, "cover_warning": cover_warning}
    return {"job": job}


@video.get("/talking/jobs")
async def talking_jobs(
    status: str | None = None,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_required_user),
):
    return {"jobs": await service.list_jobs(db, owner_uid=_talking_owner(current_user), status=status, kind="talking")}


@video.post("/talking/jobs/{job_id}/regenerate")
async def regenerate_talking_job(
    job_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_required_user),
):
    is_admin = current_user.role in {"admin", "superadmin"}
    job = await talking.regenerate_talking_job(db, job_id=job_id, actor_uid=current_user.uid, is_admin=is_admin)
    await db.commit()
    try:
        if job.get("auto_prepare") and job.get("status") == "preparing":
            await _enqueue_talking_prepare([job["id"]])
        else:
            await _enqueue([job["id"]])
    except Exception:
        logger.exception("talking regenerate saved but queue failed")
        return {"job": job, "queue_warning": "任务已保存，但排队失败，请稍后重试"}
    cover_warning = await _start_talking_cover(db, current_user, job)
    if cover_warning:
        return {"job": job, "cover_warning": cover_warning}
    return {"job": job}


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
        if not service.job_wants_cover(job):
            continue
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
    kind: str = "production",
    page: int = 1,
    page_size: int = 20,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_required_user),
):
    owner = None if current_user.role in {"admin", "superadmin"} else current_user.uid
    if kind not in {"production", "talking", "all"}:
        kind = "production"
    page = max(1, page)
    page_size = min(50, max(1, page_size))
    rows = await service.list_jobs(
        db,
        owner_uid=owner,
        status=status,
        kind=kind,
        limit=page_size + 1,
        offset=(page - 1) * page_size,
        card=True,
    )
    return {
        "jobs": rows[:page_size],
        "page": page,
        "page_size": page_size,
        "has_more": len(rows) > page_size,
    }


@video.get("/jobs/{job_id}")
async def job_detail(
    job_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_required_user),
):
    return await service.get_job(
        db,
        job_id,
        actor_uid=current_user.uid,
        is_admin=current_user.role in {"admin", "superadmin"},
    )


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
        if not service.job_wants_cover(job):
            continue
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


@mp_video.get("/talking/voices")
async def mp_talking_voices(db: AsyncSession = Depends(get_db), user: User = Depends(_mp_user)):
    return {"items": await own_voice.list_user_voices(db, owner_uid=user.uid)}


@mp_video.post("/talking/voices")
async def mp_upload_talking_voice(
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(_mp_user),
):
    data = await file.read()
    item = await own_voice.save_user_voice(
        db,
        owner_uid=user.uid,
        data=data,
        filename=file.filename or "voice.mp3",
    )
    await db.commit()
    return item


@mp_video.delete("/talking/voices/{voice_id}")
async def mp_delete_talking_voice(
    voice_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(_mp_user),
):
    await own_voice.delete_user_voice(db, owner_uid=user.uid, voice_pk=voice_id)
    await db.commit()
    return {"ok": True}


@mp_video.post("/talking/jobs")
async def mp_create_talking_jobs(
    payload: TalkingJobRequest, db: AsyncSession = Depends(get_db), user: User = Depends(_mp_user)
):
    job = await talking.create_talking_job_auto(db, owner_uid=user.uid, payload=payload.model_dump())
    await db.commit()
    try:
        await _enqueue_talking_prepare([job["id"]])
    except Exception:
        logger.exception("mp talking job saved but prepare queue failed")
        return {"job": job, "queue_warning": "任务已保存，但准备排队失败，请稍后重试"}
    cover_warning = await _start_talking_cover(db, user, job)
    if cover_warning:
        return {"job": job, "cover_warning": cover_warning}
    return {"job": job}


@mp_video.post("/talking/jobs/{job_id}/regenerate")
async def mp_regenerate_talking_job(job_id: str, db: AsyncSession = Depends(get_db), user: User = Depends(_mp_user)):
    job = await talking.regenerate_talking_job(db, job_id=job_id, actor_uid=user.uid, is_admin=False)
    await db.commit()
    try:
        if job.get("auto_prepare") and job.get("status") == "preparing":
            await _enqueue_talking_prepare([job["id"]])
        else:
            await _enqueue([job["id"]])
    except Exception:
        logger.exception("mp talking regenerate saved but queue failed")
        return {"job": job, "queue_warning": "任务已保存，但排队失败，请稍后重试"}
    cover_warning = await _start_talking_cover(db, user, job)
    if cover_warning:
        return {"job": job, "cover_warning": cover_warning}
    return {"job": job}


@mp_video.get("/jobs")
async def mp_jobs(
    status: str | None = None,
    kind: str | None = None,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(_mp_user),
):
    return {"jobs": await service.list_jobs(db, owner_uid=user.uid, status=status, kind=kind or "all")}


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
async def mp_regenerate_job(job_id: str, db: AsyncSession = Depends(get_db), user: User = Depends(_mp_user)):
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
async def mp_regenerate_cover(job_id: str, db: AsyncSession = Depends(get_db), user: User = Depends(_mp_user)):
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
