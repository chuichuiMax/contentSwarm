from __future__ import annotations

import asyncio
import hashlib
import io
import os
import uuid
from typing import Any

from PIL import Image, ImageOps, UnidentifiedImageError
from yuxi.content_cover import COVER_PROCESSING_VERSION
from yuxi.content_cover.editor_renderer import CoverEditorRenderError, render_editor_scene
from yuxi.content_cover.image2_client import Image2Client, Image2Config, Image2Error
from yuxi.content_cover.image2_concurrency import image2_concurrency_limiter
from yuxi.content_cover.constants import IMAGE2_SHARED_OWNER_UID
from yuxi.content_cover.image2_settings import resolve_image2_config
from yuxi.content_cover.poster_billboard import (
    PosterBillboardError,
    PosterBillboardQualityError,
    build_image2_protection_mask,
    evaluate_poster_quality,
    render_poster_billboard,
)
from yuxi.content_cover.renderer import (
    CoverRenderError,
    apply_site_header_overlay,
    apply_title_overlay,
    finalize_template_transfer,
    render_cover,
)
from yuxi.content_cover.schemas import CoverEditorScene, Image2Input, Image2Request, Image2Submission, TemplateAnalysis
from yuxi.content_cover.template_replication import (
    TemplateQualityError,
    TemplateReplicationError,
    _best_text_match,
    _normalize_text,
    analyze_template,
    apply_layout_overrides,
    build_copy_plan,
    build_edit_mask,
    ensure_clean_source,
    evaluate_quality,
    recognize_slot_texts,
    render_template_replication,
)
from yuxi.content_cover.templates import COVER_SIZES
from yuxi.repositories.content_cover_repository import ContentCoverRepository
from yuxi.services.content_photo_composition import GALLERY_SOURCE_ASSET_ROLES
from yuxi.services.material_upload_queue import read_material_bytes_or_thumbnail
from yuxi.services.run_queue_service import (
    append_run_stream_event,
    clear_cancel_signal,
    get_arq_pool,
    has_cancel_signal,
)
from yuxi.storage.minio.client import StorageError, get_minio_client
from yuxi.storage.postgres.manager import pg_manager
from yuxi.storage.postgres.models_content import ContentCoverAsset, ContentCoverJob
from yuxi.utils.datetime_utils import utc_now_naive
from yuxi.utils.logging_config import logger

COVER_BUCKET = os.getenv("CONTENT_COVER_BUCKET", "content-covers")
POLL_INTERVAL_SECONDS = max(0.5, float(os.getenv("IMAGE2_POLL_INTERVAL_SECONDS", "2")))
TEMPLATE_REPLICATION_V2_ENABLED = os.getenv("CONTENT_COVER_TEMPLATE_REPLICATION_V2", "true").strip().lower() == "true"
POLL_TIMEOUT_SECONDS = max(30.0, float(os.getenv("IMAGE2_POLL_TIMEOUT_SECONDS", "900")))
MAX_OUTPUT_BYTES = 30 * 1024 * 1024
MAX_OUTPUT_PIXELS = 40_000_000


class CoverJobCancelled(Exception):
    pass


async def _emit(job_id: str, event_type: str, payload: dict[str, Any]) -> None:
    await append_run_stream_event(job_id, event_type, payload)


async def _notify_content_workflow(job_id: str) -> None:
    try:
        queue = await get_arq_pool()
        await queue.enqueue_job(
            "resume_content_run_from_cover",
            job_id,
            _job_id=f"content-cover-resume:{job_id}",
        )
    except Exception:
        logger.warning("Failed to enqueue content workflow cover resume: %s", job_id, exc_info=True)


async def _set_job(job_id: str, **values: Any) -> ContentCoverJob | None:
    async with pg_manager.get_async_session_context() as db:
        job = await ContentCoverRepository(db).get_job(job_id, for_update=True)
        if job is None:
            return None
        if job.status in {"cancel_requested", "cancelled"} and values.get("status") != "cancelled":
            return job
        for key, value in values.items():
            setattr(job, key, value)
        await db.commit()
        return job


async def _sync_video_cover(
    cover_job_id: str,
    *,
    status: str,
    asset_ids: list[str] | None = None,
    error_message: str | None = None,
) -> None:
    try:
        async with pg_manager.get_async_session_context() as db:
            cover_job = await ContentCoverRepository(db).get_job(cover_job_id)
            if cover_job is None:
                return
            video_job_id = str((cover_job.request_json or {}).get("parameters", {}).get("video_job_id") or "").strip()
            if not video_job_id:
                return
            from yuxi.video.service import apply_cover_job_result

            await apply_cover_job_result(
                db,
                video_job_id=video_job_id,
                cover_job_id=cover_job_id,
                status=status,
                asset_ids=asset_ids,
                error_message=error_message,
            )
            await db.commit()
    except Exception:
        logger.exception("sync video cover result failed: %s", cover_job_id)


async def _record_provider_task(job: ContentCoverJob, index: int, task_id: str) -> None:
    result_json = dict(job.result_json or {})
    provider_task_ids = list(result_json.get("provider_task_ids") or [])
    while len(provider_task_ids) <= index:
        provider_task_ids.append(None)
    provider_task_ids[index] = task_id
    result_json["provider_task_ids"] = provider_task_ids
    job.provider_task_id = task_id
    job.result_json = result_json
    await _set_job(job.id, provider_task_id=task_id, result_json=result_json)


async def _check_cancelled(job_id: str) -> None:
    if await has_cancel_signal(job_id):
        raise CoverJobCancelled
    async with pg_manager.get_async_session_context() as db:
        job = await ContentCoverRepository(db).get_job(job_id)
        if job is None or job.status in {"cancel_requested", "cancelled"}:
            raise CoverJobCancelled


async def _finish_cancelled(job_id: str) -> None:
    await _set_job(
        job_id,
        status="cancelled",
        error_code="COVER_JOB_CANCELLED",
        error_message="用户已取消任务",
        completed_at=utc_now_naive(),
    )
    await _emit(job_id, "end", {"status": "cancelled"})


async def _download_asset(asset: ContentCoverAsset) -> bytes:
    try:
        data, _content_type = await read_material_bytes_or_thumbnail(asset)
    except StorageError as exc:
        raise RuntimeError(f"封面素材读取失败：{asset.id}") from exc
    return data


def _output_title_overlay(job: ContentCoverJob) -> str:
    from yuxi.content_cover.ai_cover_prompt import ai_cover_suppresses_post_title_overlay

    request = job.request_json or {}
    variant = str((request.get("parameters") or {}).get("ai_cover_prompt_variant") or "")
    if (
        job.mode in {"hycanvas", "poster_billboard", "editor_render"}
        or request.get("template_replicate")
        or request.get("render_copy_with_image2")
        or request.get("render_prompt_text")
        or ai_cover_suppresses_post_title_overlay(variant)
    ):
        return ""
    return str(request.get("title") or "").strip()


def _site_header_overlay(job: ContentCoverJob) -> dict[str, str] | None:
    request = job.request_json or {}
    payload = (request.get("parameters") or {}).get("ai_cover_site_header")
    if not isinstance(payload, dict):
        return None
    line1 = str(payload.get("line1") or "").strip()
    line2 = str(payload.get("line2") or "").strip()
    if not line1 and not line2:
        return None
    return {"line1": line1, "line2": line2}


def _normalize_output(
    data: bytes,
    *,
    target_size: tuple[int, int] | None = None,
    title: str = "",
    site_header: dict[str, str] | None = None,
) -> tuple[bytes, int, int]:
    if len(data) > MAX_OUTPUT_BYTES:
        raise Image2Error("IMAGE2_IMAGE_TOO_LARGE", "image2 返回的图片超过 30 MB")
    try:
        with Image.open(io.BytesIO(data)) as source:
            source_width, source_height = source.size
            if (
                source_width < 2
                or source_height < 2
                or max(source_width, source_height) > 8192
                or source_width * source_height > MAX_OUTPUT_PIXELS
            ):
                raise Image2Error("IMAGE2_INVALID_IMAGE", "image2 返回的图片尺寸无效")
            image = ImageOps.exif_transpose(source).convert("RGBA")
            image.load()
            if target_size and image.size != target_size:
                image = ImageOps.fit(image, target_size, Image.Resampling.LANCZOS, centering=(0.5, 0.5))
            if site_header:
                image = apply_site_header_overlay(
                    image,
                    site_header.get("line1", ""),
                    site_header.get("line2", ""),
                )
            elif title.strip():
                image = apply_title_overlay(image, title)
            image = image.convert("RGB")
            width, height = image.size
            output = io.BytesIO()
            image.save(output, format="PNG", optimize=True)
            return output.getvalue(), width, height
    except Image2Error:
        raise
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise Image2Error("IMAGE2_INVALID_IMAGE", "image2 返回的内容不是有效图片") from exc


async def _store_outputs(job: ContentCoverJob, outputs: list[bytes]) -> list[str]:
    asset_ids: list[str] = []
    uploaded_objects: list[tuple[str, str]] = []
    requested_size = COVER_SIZES.get((job.request_json or {}).get("size") or "")
    target_size = (requested_size["width"], requested_size["height"]) if requested_size is not None else None
    template_replicate = bool((job.request_json or {}).get("template_replicate"))
    poster_billboard = job.mode == "poster_billboard"
    editor_render = job.mode == "editor_render"
    try:
        async with pg_manager.get_async_session_context() as db:
            repo = ContentCoverRepository(db)
            from sqlalchemy import select
            from yuxi.storage.postgres.models_content import ContentTask

            task = (
                await db.scalar(select(ContentTask).where(ContentTask.id == job.content_task_id))
                if job.content_task_id else None
            )
            form_values = ((task.brief_json or {}).get("form_values") or {}) if task else {}
            source_channel = "mp" if form_values.get("mp_content_code") or form_values.get("mp_service_entry") else "pc"
            if task is not None:
                from yuxi.services.personal_gallery_settings import (
                    load_personal_gallery_settings,
                    require_personal_gallery,
                )
                require_personal_gallery(await load_personal_gallery_settings(db), "works")
            for index, raw in enumerate(outputs):
                normalized, width, height = _normalize_output(
                    raw,
                    target_size=target_size,
                    title=_output_title_overlay(job),
                    site_header=_site_header_overlay(job),
                )
                parameters = (job.request_json or {}).get("parameters") or {}
                if (
                    str(parameters.get("cover_kind") or "") == "video"
                    or str(parameters.get("video_job_id") or "").strip()
                ):
                    from yuxi.video.cover_overflow import (
                        VideoCoverOverflowError,
                        assert_video_cover_text_inside_safe_zone,
                    )

                    try:
                        await asyncio.to_thread(assert_video_cover_text_inside_safe_zone, normalized)
                    except VideoCoverOverflowError as exc:
                        raise CoverRenderError(str(exc)) from exc
                asset_id = f"cca_{uuid.uuid4().hex}"
                object_name = f"content-covers/{job.owner_uid}/{job.id}/output-{index + 1}.png"
                uploaded = await get_minio_client().aupload_file(
                    bucket_name=COVER_BUCKET,
                    object_name=object_name,
                    data=normalized,
                    content_type="image/png",
                )
                uploaded_objects.append((uploaded.bucket_name, uploaded.object_name))
                await repo.create_asset(
                    id=asset_id,
                    owner_uid=job.owner_uid,
                    tenant_id=job.tenant_id,
                    content_task_id=job.content_task_id,
                    role="output",
                    original_file_name=f"cover-{index + 1}.png",
                    content_type="image/png",
                    file_size=len(normalized),
                    image_width=width,
                    image_height=height,
                    sha256=hashlib.sha256(normalized).hexdigest(),
                    bucket_name=uploaded.bucket_name,
                    object_name=uploaded.object_name,
                    metadata_json={
                        **({"source": "content_production", "source_channel": source_channel,
                            "source_folder": "works"} if task is not None else {}),
                        "job_id": job.id,
                        "mode": job.mode,
                        "template_replicate": template_replicate,
                        "poster_billboard": poster_billboard,
                        "editor_render": editor_render,
                        "editor_project_id": (job.request_json or {}).get("project_id") if editor_render else None,
                        "derived_from_asset_id": (
                            (job.request_json or {}).get("source_asset_id") if editor_render else None
                        ),
                        "generation_strategy": (
                            "image2_masked_edit_deterministic_layers_v2"
                            if template_replicate
                            else "poster_deterministic_layers_v1"
                            if poster_billboard
                            else "editor_scene_v1"
                            if editor_render
                            else "default"
                        ),
                        "quality_report": (
                            ((job.result_json or {}).get("quality_reports") or [{}])[index]
                            if template_replicate and index < len((job.result_json or {}).get("quality_reports") or [])
                            else {}
                        ),
                        "poster_quality_report": (
                            ((job.result_json or {}).get("quality_reports") or [{}])[index]
                            if poster_billboard and index < len((job.result_json or {}).get("quality_reports") or [])
                            else {}
                        ),
                    },
                )
                # 我的作品 aggregates successful task outputs by asset ID.
                # Do not create a second material-library attachment for a cover.
                asset_ids.append(asset_id)
            await db.commit()
    except Exception:
        for bucket_name, object_name in uploaded_objects:
            try:
                await get_minio_client().adelete_file(bucket_name, object_name)
            except Exception:
                logger.warning("Failed to clean cover output object: %s/%s", bucket_name, object_name)
        raise
    return asset_ids


async def _load_job_assets(
    job: ContentCoverJob,
) -> tuple[list[ContentCoverAsset], ContentCoverAsset | None, ContentCoverAsset | None]:
    request = job.request_json or {}
    source_ids = request.get("asset_ids") if job.mode == "compose" else request.get("source_asset_ids")
    source_ids = list(source_ids or [])
    async with pg_manager.get_async_session_context() as db:
        repo = ContentCoverRepository(db)
        sources = await repo.get_assets_for_user(source_ids, job.owner_uid, allow_material_use=True)
        if len(sources) != len(source_ids):
            raise RuntimeError("封面任务引用的原图已不存在")
        template = None
        if request.get("template_asset_id"):
            template = await repo.get_asset_for_user(request["template_asset_id"], job.owner_uid)
            if template is None:
                raise RuntimeError("封面任务引用的模板图已不存在")
        mask = None
        if request.get("mask_asset_id"):
            mask = await repo.get_asset_for_user(request["mask_asset_id"], job.owner_uid)
            if mask is None:
                raise RuntimeError("封面任务引用的蒙版图已不存在")
        return sources, template, mask


async def _run_editor_render(job: ContentCoverJob) -> list[bytes]:
    request = job.request_json or {}
    base_asset_id = str(request.get("base_asset_id") or "")
    if not base_asset_id:
        raise CoverEditorRenderError("编辑任务缺少画板底图")
    async with pg_manager.get_async_session_context() as db:
        asset = await ContentCoverRepository(db).get_asset_for_user(base_asset_id, job.owner_uid)
    if asset is None:
        raise CoverEditorRenderError("画板底图已不存在")
    scene = CoverEditorScene.model_validate(request.get("scene") or {}).model_dump(mode="json")
    if scene["canvas"]["background_asset_id"] != asset.id:
        raise CoverEditorRenderError("画板场景与底图不一致")
    background_data = await _download_asset(asset)
    try:
        background = Image.open(io.BytesIO(background_data))
        background.load()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise CoverEditorRenderError("画板底图不是有效图片") from exc
    output = await asyncio.to_thread(render_editor_scene, background, scene)
    return [output]


async def _run_compose(job: ContentCoverJob) -> list[bytes]:
    sources, _, _ = await _load_job_assets(job)
    await _check_cancelled(job.id)
    image_bytes = [await _download_asset(asset) for asset in sources]
    request = job.request_json or {}
    rendered = await asyncio.to_thread(
        render_cover,
        image_bytes,
        template_id=request["template_id"],
        theme_id=request["theme_id"],
        size=request["size"],
        layout=request.get("layout") or {},
    )
    return [rendered]


async def _run_hycanvas(job: ContentCoverJob) -> tuple[list[bytes], dict[str, Any]]:
    from yuxi.content_cover.schemas import HyCanvasDesignCreate
    from yuxi.services.hycanvas_service import HyCanvasClient

    sources, _, _ = await _load_job_assets(job)
    request = job.request_json or {}
    if len(sources) != 1:
        raise RuntimeError("单图封面需要一张图库主图")
    source = sources[0]
    client = HyCanvasClient.from_env()
    image = (await _download_asset(source), source.content_type, source.original_file_name)
    design = await client.create_design(
        HyCanvasDesignCreate(
            artifact_id=job.content_task_id or job.id,
            template_id=request["template_id"],
            title=request["title"],
            fields=request.get("fields") or {},
            image_asset_id=source.id,
        ),
        image=image,
        image_field_label=request.get("image_field_label"),
    )
    png, _ = await client.render_png(design["design_id"])
    return [png], {
        **design,
        "template_id": request["template_id"],
        "title": request["title"],
        "fields": request.get("fields") or {},
        "source_image_asset_id": source.id,
    }


async def _as_image2_input(asset: ContentCoverAsset) -> Image2Input:
    return Image2Input(
        data=await _download_asset(asset),
        content_type=asset.content_type,
        file_name=asset.original_file_name,
    )


def _compact_template_reference(
    data: bytes,
    file_name: str,
    *,
    target_size: tuple[int, int] | None = None,
) -> Image2Input:
    """Keep multipart references lossless and aligned with the edit mask."""
    try:
        with Image.open(io.BytesIO(data)) as source:
            image = ImageOps.exif_transpose(source).convert("RGBA")
            if target_size is not None:
                image = ImageOps.fit(image, target_size, Image.Resampling.LANCZOS)
            else:
                image.thumbnail((1536, 1536), Image.Resampling.LANCZOS)
            output = io.BytesIO()
            image.save(output, format="PNG", optimize=True)
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise CoverRenderError("模板复刻素材不是有效图片") from exc
    stem = file_name.rsplit(".", 1)[0] or "reference"
    return Image2Input(
        data=output.getvalue(),
        content_type="image/png",
        file_name=f"{stem}-reference.png",
    )


def _open_worker_image(data: bytes) -> Image.Image:
    try:
        with Image.open(io.BytesIO(data)) as source:
            image = ImageOps.exif_transpose(source).convert("RGBA")
            image.load()
            return image
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise TemplateReplicationError("模板复刻素材不是有效图片") from exc


async def _load_image2_config(_owner_uid: str | None = None):
    del _owner_uid
    async with pg_manager.get_async_session_context() as db:
        return await resolve_image2_config(db)


async def _poll_image2(
    job: ContentCoverJob,
    client: Image2Client,
    result: Image2Submission,
    *,
    progress_start: int,
    progress_end: int,
    deadline: float,
) -> Image2Submission:
    if result.status != "pending":
        return result
    if not result.provider_task_id:
        raise Image2Error("IMAGE2_INVALID_RESPONSE", "image2 异步响应缺少任务 ID")
    await _set_job(
        job.id,
        provider_task_id=result.provider_task_id,
        status="polling",
        progress=progress_start,
    )
    await _emit(job.id, "progress", {"status": "polling", "progress": progress_start})
    loop = asyncio.get_running_loop()
    progress = progress_start
    while loop.time() < deadline:
        await _check_cancelled(job.id)
        await asyncio.sleep(POLL_INTERVAL_SECONDS)
        result = await client.poll(result.provider_task_id)
        if result.status == "completed":
            return result
        if result.status == "failed":
            raise Image2Error("IMAGE2_GENERATION_FAILED", result.error_message or "image2 生成失败")
        progress = min(progress_end, progress + 2)
        await _set_job(job.id, progress=progress)
        await _emit(job.id, "progress", {"status": "polling", "progress": progress})
    raise Image2Error("IMAGE2_POLL_TIMEOUT", "image2 异步任务等待超时", retryable=True)


def _style_copy_ok(recognized: dict[str, str], title: str, subtitle: str) -> bool:
    joined = _normalize_text("".join(recognized.values()))
    return joined == _normalize_text(f"{title}{subtitle}")


def _style_slot_overrides(
    analysis: TemplateAnalysis,
    recognized: dict[str, str],
    title: str,
    subtitle: str,
) -> dict[str, str] | None:
    slots = list(analysis.text_slots)
    overrides: dict[str, str] = {}
    for role, text in (("title", title), ("subtitle", subtitle)):
        if not text.strip():
            continue
        available = [slot for slot in slots if slot.id not in overrides]
        if not available:
            return None
        norm = _normalize_text(text)
        best = max(available, key=lambda slot: _best_text_match(norm, _normalize_text(recognized.get(slot.id, ""))))
        if _best_text_match(norm, _normalize_text(recognized.get(best.id, ""))) < 0.4:
            role_matches = [slot for slot in available if slot.role == role]
            if role_matches:
                best = role_matches[0]
            elif role == "subtitle":
                best = max(available, key=lambda slot: slot.box.width * slot.box.height)
            else:
                return None
        overrides[best.id] = text.strip()
    return overrides


async def _finalize_style_reference(
    job: ContentCoverJob,
    client: Image2Client,
    draft_raw: bytes,
    *,
    template_data: bytes,
    request_data: dict[str, Any],
    target_size: tuple[int, int],
    deadline: float,
) -> bytes:
    template_texts = request_data.get("template_texts") or {}
    title = str(template_texts.get("title") or request_data.get("title") or "").strip()
    subtitle = str(template_texts.get("subtitle") or "").strip()
    source = str(template_texts.get("source") or "manual")
    draft_image = _open_worker_image(draft_raw)
    analysis = None
    recognized: dict[str, str] = {}
    if draft_image.size == target_size:
        try:
            analysis = await asyncio.to_thread(analyze_template, draft_image, target_size=target_size)
        except TemplateReplicationError:
            analysis = None
    if analysis is not None:
        recognized = await asyncio.to_thread(recognize_slot_texts, draft_image, analysis)
        if _style_copy_ok(recognized, title, subtitle):
            job.result_json = {
                **(job.result_json or {}),
                "style_reference": {"stage": "draft_accepted", "recognized_text": recognized},
            }
            await _set_job(job.id, result_json=job.result_json)
            return draft_raw

    async def erase_text(image_raw: bytes, edit_analysis: TemplateAnalysis) -> bytes:
        await _emit(job.id, "progress", {"status": "repairing", "progress": 82})
        repair_request = Image2Request(
            mode="mask",
            prompt=(
                "将透明区域抹除文字并补全为与周围画面一致的内容，"
                "不要生成任何文字、字母、数字、Logo 或水印；不透明区域必须逐像素保留原图。"
            ),
            negative_prompt=request_data.get("negative_prompt"),
            size=request_data.get("size") or "1080x1440",
            n=1,
            source_images=[_compact_template_reference(image_raw, "style-draft.png", target_size=target_size)],
            mask_image=Image2Input(
                data=build_edit_mask(edit_analysis),
                content_type="image/png",
                file_name="style-text-mask.png",
            ),
            extra={"quality": "high", "output_format": "png"},
        )
        result = await client.submit(repair_request, idempotency_key=f"{job.id}:style-repair")
        result = await _poll_image2(job, client, result, progress_start=82, progress_end=94, deadline=deadline)
        if not result.images:
            raise Image2Error("IMAGE2_RESULT_EMPTY", "image2 修复任务完成但没有返回图片")
        return (await client.read_output(result.images[0]))[0]

    async def render_and_check(
        canvas_image: Image.Image,
        render_analysis: TemplateAnalysis,
        copy_plan,
        generated_image: Image.Image,
        stage: str,
    ) -> bytes:
        raw, overflow_count = await asyncio.to_thread(
            render_template_replication,
            canvas_image,
            canvas_image,
            render_analysis,
            copy_plan,
            generated=generated_image,
        )
        output_image = _open_worker_image(raw)
        recognized_out = await asyncio.to_thread(recognize_slot_texts, output_image, render_analysis)
        report = await asyncio.to_thread(
            evaluate_quality,
            canvas_image,
            output_image,
            render_analysis,
            copy_plan,
            overflow_count=overflow_count,
            recognized_text=recognized_out,
        )
        if report.passed and not _style_copy_ok(recognized_out, title, subtitle):
            report = report.model_copy(update={"passed": False, "failures": [*report.failures, "输出文案与期望不一致"]})
        quality_reports = list((job.result_json or {}).get("quality_reports") or [])
        quality_reports.append(report.model_dump(mode="json"))
        job.result_json = {
            **(job.result_json or {}),
            "quality_reports": quality_reports,
            "style_reference": {"stage": stage, "recognized_text": recognized_out},
        }
        await _set_job(job.id, result_json=job.result_json)
        if not report.passed:
            raise TemplateQualityError(report)
        return raw

    overrides = _style_slot_overrides(analysis, recognized, title, subtitle) if analysis is not None else None
    if analysis is not None and overrides is not None:
        textless_raw = await erase_text(draft_raw, analysis)
        copy_plan = build_copy_plan(
            analysis,
            title=title,
            subtitle=subtitle,
            tags=[],
            source=source,
            overrides=overrides,
            unmapped="blank",
        )
        return await render_and_check(
            draft_image,
            analysis,
            copy_plan,
            _open_worker_image(textless_raw),
            "repaired",
        )

    clean_image = draft_image
    if analysis is not None:
        clean_image = _open_worker_image(await erase_text(draft_raw, analysis))
    reference_image = _open_worker_image(template_data)
    reference_analysis = await asyncio.to_thread(analyze_template, reference_image, target_size=target_size)
    copy_plan = build_copy_plan(
        reference_analysis,
        title=title,
        subtitle=subtitle,
        tags=[],
        source=source,
        overrides=dict(request_data.get("copy_overrides") or {}),
        unmapped="blank",
    )
    return await render_and_check(clean_image, reference_analysis, copy_plan, clean_image, "reference_layout")


async def _refit_video_cover_outputs(
    job: ContentCoverJob,
    outputs: list[bytes],
    image2_config: Image2Config | None,
) -> list[bytes]:
    request = dict(job.request_json or {})
    parameters = request.get("parameters") or {}
    if str(parameters.get("cover_kind") or "") != "video" and not str(parameters.get("video_job_id") or "").strip():
        return outputs
    if not outputs:
        return outputs
    from yuxi.video.cover_overflow import VideoCoverOverflowError, next_video_cover_fonts_after_overflow
    from yuxi.video.service import replace_video_cover_font_limits, video_cover_font_sizes

    title = str(request.get("title") or "").strip()
    subtitle = str(request.get("subtitle") or "").strip()
    title_px, subtitle_px = video_cover_font_sizes(title=title, subtitle=subtitle)
    if title_px < 40 or subtitle_px < 40:
        raise CoverRenderError("封面文字按比例缩小后仍小于 40 号，无法生成")
    requested_size = COVER_SIZES.get(request.get("size") or "")
    target_size = (requested_size["width"], requested_size["height"]) if requested_size is not None else None
    current = outputs
    for _attempt in range(3):
        normalized, _width, _height = _normalize_output(
            current[0],
            target_size=target_size,
            title=_output_title_overlay(job),
            site_header=_site_header_overlay(job),
        )
        try:
            shrunk = await asyncio.to_thread(
                next_video_cover_fonts_after_overflow,
                normalized,
                title=title,
                subtitle=subtitle,
                title_px=title_px,
                subtitle_px=subtitle_px,
            )
        except VideoCoverOverflowError as exc:
            raise CoverRenderError(str(exc)) from exc
        if shrunk is None:
            return current
        title_px, subtitle_px = shrunk
        request["prompt"] = (
            replace_video_cover_font_limits(
                str(request.get("prompt") or ""),
                title=title,
                subtitle=subtitle,
                title_px=title_px,
                subtitle_px=subtitle_px,
            )
            + "\n\n上一张封面的文字越出了安全区。请按上面的字号重画，"
            + "并把标题和副标题整体移到安全区以内，四边留出空隙，不要贴边。"
        )
        job.request_json = request
        current = await _run_image2(job, image2_config)
        if not current:
            raise CoverRenderError("封面文字按比例缩小后仍超出安全区")
    raise CoverRenderError("封面文字按比例缩小后仍超出安全区")


async def _run_image2(job: ContentCoverJob, image2_config: Image2Config | None = None) -> list[bytes]:
    sources, template, mask = await _load_job_assets(job)
    request_data = job.request_json or {}
    await _check_cancelled(job.id)
    requested_count = int(request_data.get("n") or 1)
    template_replicate = bool(request_data.get("template_replicate"))
    style_reference = template_replicate and str(request_data.get("reference_mode") or "replicate") == "style"
    template_data = None
    source_data = None
    template_analysis = None
    copy_plan = None
    template_image = None
    source_image = None
    requested_size = COVER_SIZES.get(request_data.get("size") or "")
    if style_reference:
        if template is None or len(sources) != 1:
            raise CoverRenderError("风格参考创作需要一张参考图和一张背景图")
        if requested_size is None:
            raise CoverRenderError("风格参考输出尺寸不支持")
        template_data, source_data = await asyncio.gather(
            _download_asset(template),
            _download_asset(sources[0]),
        )
        image2_request = Image2Request(
            mode="multi_reference",
            prompt=request_data.get("prompt") or "",
            negative_prompt=request_data.get("negative_prompt"),
            size=request_data.get("size") or "1080x1440",
            n=1,
            source_images=[
                _compact_template_reference(
                    source_data,
                    sources[0].original_file_name,
                    target_size=(requested_size["width"], requested_size["height"]),
                )
            ],
            template_image=_compact_template_reference(
                template_data,
                template.original_file_name,
                target_size=(requested_size["width"], requested_size["height"]),
            ),
            extra=request_data.get("parameters") or {},
        )
    elif template_replicate:
        if template is None or len(sources) != 1:
            raise CoverRenderError("模板复刻需要一张模板图和一张原图")
        if requested_size is None:
            raise CoverRenderError("模板复刻输出尺寸不支持")
        template_data, source_data = await asyncio.gather(
            _download_asset(template),
            _download_asset(sources[0]),
        )
        template_image = _open_worker_image(template_data)
        source_image = _open_worker_image(source_data)
        cached_analysis = (
            (getattr(template, "metadata_json", {}) or {}).get("template_replication_analysis") or {}
        ).get(request_data.get("size") or "1080x1440")
        if cached_analysis and cached_analysis.get("processing_version") == COVER_PROCESSING_VERSION:
            template_analysis = TemplateAnalysis.model_validate(cached_analysis)
        else:
            template_analysis = await asyncio.to_thread(
                analyze_template,
                template_image,
                target_size=(requested_size["width"], requested_size["height"]),
            )
        template_analysis = apply_layout_overrides(
            template_analysis,
            dict(request_data.get("layout_overrides") or {}),
        )
        await asyncio.to_thread(ensure_clean_source, source_image, template_analysis)
        template_texts = request_data.get("template_texts") or {}
        copy_plan = build_copy_plan(
            template_analysis,
            title=str(template_texts.get("title") or request_data.get("title") or ""),
            subtitle=str(template_texts.get("subtitle") or ""),
            tags=list(template_texts.get("tags") or []),
            source=str(template_texts.get("source") or "template"),
            overrides=dict(request_data.get("copy_overrides") or {}),
        )
        mask_data = build_edit_mask(template_analysis)
        plan_result = {
            **(job.result_json or {}),
            "template_analysis": template_analysis.model_dump(mode="json"),
            "copy_plan": copy_plan.model_dump(mode="json"),
            "render_plan": {
                "processing_version": template_analysis.processing_version,
                "target_width": requested_size["width"],
                "target_height": requested_size["height"],
                "source_fit": "cover",
                "image2_mode": "edit",
                "editable_regions": [item.model_dump() for item in template_analysis.editable_regions],
            },
        }
        job.result_json = plan_result
        await _set_job(job.id, result_json=plan_result)
        image2_request = Image2Request(
            mode="multi_reference",
            prompt=(
                f"{request_data.get('prompt') or ''}\n\n"
                "严格执行蒙版编辑：只在透明区域生成与模板一致的纯视觉面板、贴纸和装饰，"
                "不要生成任何汉字、字母、数字、Logo 或水印；不透明区域必须逐像素保留原图。"
            ),
            negative_prompt=request_data.get("negative_prompt"),
            size=request_data.get("size") or "1080x1440",
            n=1,
            source_images=[
                _compact_template_reference(
                    source_data,
                    sources[0].original_file_name,
                    target_size=(requested_size["width"], requested_size["height"]),
                )
            ],
            template_image=_compact_template_reference(
                template_data,
                template.original_file_name,
                target_size=(requested_size["width"], requested_size["height"]),
            ),
            mask_image=Image2Input(
                data=mask_data,
                content_type="image/png",
                file_name="template-edit-mask.png",
            ),
            extra=request_data.get("parameters") or {},
        )
    else:
        image2_request = Image2Request(
            mode=job.mode,
            prompt=request_data.get("prompt") or "",
            negative_prompt=request_data.get("negative_prompt"),
            size=request_data.get("size") or "1080x1440",
            n=1,
            source_images=[await _as_image2_input(asset) for asset in sources],
            template_image=await _as_image2_input(template) if template else None,
            mask_image=await _as_image2_input(mask) if mask else None,
            extra=request_data.get("parameters") or {},
        )
    provider_task_ids = list((job.result_json or {}).get("provider_task_ids") or [])
    if not provider_task_ids and job.provider_task_id:
        provider_task_ids.append(job.provider_task_id)
    outputs: list[bytes] = []
    deadline = asyncio.get_running_loop().time() + POLL_TIMEOUT_SECONDS
    image2_config = image2_config or await _load_image2_config(job.owner_uid)
    async with Image2Client(image2_config) as client:
        for index in range(requested_count):
            await _check_cancelled(job.id)
            progress_start = 20 + int(index * 60 / requested_count)
            progress_end = 20 + int((index + 1) * 60 / requested_count)
            if index < len(provider_task_ids) and provider_task_ids[index]:
                result = Image2Submission(provider_task_id=provider_task_ids[index], status="pending")
            else:
                await _emit(job.id, "progress", {"status": "submitting", "progress": progress_start})
                idempotency_key = job.id if requested_count == 1 else f"{job.id}:{index}"
                result = await client.submit(image2_request, idempotency_key=idempotency_key)
                if result.provider_task_id:
                    await _record_provider_task(job, index, result.provider_task_id)
            result = await _poll_image2(
                job,
                client,
                result,
                progress_start=progress_start,
                progress_end=progress_end,
                deadline=deadline,
            )
            if not result.images:
                raise Image2Error("IMAGE2_RESULT_EMPTY", "image2 任务完成但没有返回图片")
            download_progress = progress_end
            await _set_job(job.id, status="downloading", progress=download_progress)
            await _emit(
                job.id,
                "progress",
                {"status": "downloading", "progress": download_progress},
            )
            raw = (await client.read_output(result.images[0]))[0]
            if style_reference:
                if template_data is None or requested_size is None:
                    raise CoverRenderError("风格参考上下文缺失")
                raw = await _finalize_style_reference(
                    job,
                    client,
                    raw,
                    template_data=template_data,
                    request_data=request_data,
                    target_size=(requested_size["width"], requested_size["height"]),
                    deadline=deadline,
                )
            elif template_replicate and TEMPLATE_REPLICATION_V2_ENABLED:
                if (
                    template_data is None
                    or source_data is None
                    or requested_size is None
                    or template_analysis is None
                    or copy_plan is None
                    or template_image is None
                    or source_image is None
                ):
                    raise CoverRenderError("模板复刻上下文缺失")
                generated_image = _open_worker_image(raw)
                raw, overflow_count = await asyncio.to_thread(
                    render_template_replication,
                    source_image,
                    template_image,
                    template_analysis,
                    copy_plan,
                    generated=generated_image,
                )
                output_image = _open_worker_image(raw)
                recognized = await asyncio.to_thread(recognize_slot_texts, output_image, template_analysis)
                report = await asyncio.to_thread(
                    evaluate_quality,
                    source_image,
                    output_image,
                    template_analysis,
                    copy_plan,
                    overflow_count=overflow_count,
                    recognized_text=recognized,
                )
                quality_reports = list((job.result_json or {}).get("quality_reports") or [])
                quality_reports.append(report.model_dump(mode="json"))
                job.result_json = {**(job.result_json or {}), "quality_reports": quality_reports}
                await _set_job(job.id, result_json=job.result_json)
                if not report.passed:
                    raise TemplateQualityError(report)
            elif template_replicate:
                if template_data is None or source_data is None or requested_size is None:
                    raise CoverRenderError("模板复刻上下文缺失")
                template_texts = request_data.get("template_texts") or {}
                raw = await asyncio.to_thread(
                    finalize_template_transfer,
                    template_data,
                    source_data,
                    raw,
                    target_size=(requested_size["width"], requested_size["height"]),
                    title=str(template_texts.get("title") or request_data.get("title") or ""),
                    subtitle=str(template_texts.get("subtitle") or ""),
                    tags=list(template_texts.get("tags") or []),
                )
            outputs.append(raw)
    return outputs


async def _run_poster_billboard(job: ContentCoverJob, image2_config: Image2Config | None = None) -> list[bytes]:
    request = job.request_json or {}
    snapshot = dict(request.get("poster_template_snapshot") or {})
    product_asset_id = str(request.get("product_asset_id") or "")
    template_asset_id = str(snapshot.get("asset_id") or "")
    if not product_asset_id or not template_asset_id or not snapshot.get("product_box"):
        raise PosterBillboardError("大字报任务缺少蒙版或产品区域快照")
    async with pg_manager.get_async_session_context() as db:
        repo = ContentCoverRepository(db)
        product_asset = await repo.get_asset_for_user(product_asset_id, job.owner_uid, allow_material_use=True)
        template_asset = await repo.get_asset_for_user(template_asset_id, job.owner_uid)
    if product_asset is None or product_asset.role not in GALLERY_SOURCE_ASSET_ROLES:
        raise PosterBillboardError("大字报任务引用的产品图已不存在")
    if template_asset is None or template_asset.role != "poster_template":
        raise PosterBillboardError("大字报任务引用的蒙版已不存在")
    template_data, product_data = await asyncio.gather(
        _download_asset(template_asset),
        _download_asset(product_asset),
    )
    template_image = _open_worker_image(template_data)
    product_image = _open_worker_image(product_data)
    transform = dict(request.get("transform") or {})
    copy_plan = dict(request.get("copy_plan") or {})
    requested_count = int(request.get("n") or 1)
    enhance = bool(request.get("enhance_with_image2"))
    await _check_cancelled(job.id)

    preview_data, preview_metadata = await asyncio.to_thread(
        render_poster_billboard,
        template_image,
        product_image,
        snapshot,
        copy_plan,
        transform=transform,
    )
    if not enhance:
        output_image = _open_worker_image(preview_data)
        report = await asyncio.to_thread(evaluate_poster_quality, output_image, snapshot, preview_metadata)
        job.result_json = {**(job.result_json or {}), "copy_plan": copy_plan, "quality_reports": [report]}
        await _set_job(job.id, result_json=job.result_json)
        if not report["passed"]:
            raise PosterBillboardQualityError(report)
        return [preview_data]

    if snapshot.get("template_type") != "alpha_overlay":
        raise PosterBillboardError("不透明画板当前仅支持确定性合成，转换为透明蒙版后才能开启 image2 美化")
    protection_mask, has_editable_area = await asyncio.to_thread(build_image2_protection_mask, snapshot)
    if not has_editable_area:
        raise PosterBillboardError("该蒙版没有可供 image2 美化的未锁定区域")
    image2_request = Image2Request(
        mode="mask",
        prompt=(
            "只优化未锁定区域的背景质感、产品周围光影与边缘过渡，保持小红书商业海报质感。"
            "禁止生成或修改任何文字、字母、数字、Logo、产品主体、版式、边框和装饰。\n"
            f"{str(request.get('enhancement_prompt') or '').strip()}"
        ).strip(),
        negative_prompt=(
            f"{str(request.get('negative_prompt') or '').strip()}，"
            "乱码文字，伪造品牌，产品变形，新增产品，修改版式，移动装饰，马赛克，棋盘格"
        ).strip("，"),
        size="1080x1440",
        n=1,
        source_images=[Image2Input(data=preview_data, content_type="image/png", file_name="poster-preview.png")],
        mask_image=Image2Input(
            data=protection_mask,
            content_type="image/png",
            file_name="poster-protection-mask.png",
        ),
        extra={"quality": "high", "output_format": "png"},
    )
    provider_task_ids = list((job.result_json or {}).get("provider_task_ids") or [])
    if not provider_task_ids and job.provider_task_id:
        provider_task_ids.append(job.provider_task_id)
    outputs: list[bytes] = []
    quality_reports: list[dict[str, Any]] = []
    deadline = asyncio.get_running_loop().time() + POLL_TIMEOUT_SECONDS
    image2_config = image2_config or await _load_image2_config(job.owner_uid)
    async with Image2Client(image2_config) as client:
        for index in range(requested_count):
            await _check_cancelled(job.id)
            progress_start = 20 + int(index * 60 / requested_count)
            progress_end = 20 + int((index + 1) * 60 / requested_count)
            if index < len(provider_task_ids) and provider_task_ids[index]:
                result = Image2Submission(provider_task_id=provider_task_ids[index], status="pending")
            else:
                await _emit(job.id, "progress", {"status": "submitting", "progress": progress_start})
                result = await client.submit(
                    image2_request,
                    idempotency_key=job.id if requested_count == 1 else f"{job.id}:{index}",
                )
                if result.provider_task_id:
                    await _record_provider_task(job, index, result.provider_task_id)
            result = await _poll_image2(
                job,
                client,
                result,
                progress_start=progress_start,
                progress_end=progress_end,
                deadline=deadline,
            )
            if not result.images:
                raise Image2Error("IMAGE2_RESULT_EMPTY", "image2 任务完成但没有返回图片")
            enhanced_data = (await client.read_output(result.images[0]))[0]
            enhanced_image = _open_worker_image(enhanced_data)
            rendered, metadata = await asyncio.to_thread(
                render_poster_billboard,
                template_image,
                product_image,
                snapshot,
                copy_plan,
                transform=transform,
                enhanced_background=enhanced_image,
            )
            output_image = _open_worker_image(rendered)
            report = await asyncio.to_thread(evaluate_poster_quality, output_image, snapshot, metadata)
            quality_reports.append(report)
            if not report["passed"]:
                raise PosterBillboardQualityError(report)
            outputs.append(rendered)
    job.result_json = {
        **(job.result_json or {}),
        "copy_plan": copy_plan,
        "quality_reports": quality_reports,
    }
    await _set_job(job.id, result_json=job.result_json)
    return outputs


async def process_content_cover_job(ctx: dict, job_id: str) -> None:
    del ctx
    cancelled_before_start = False
    async with pg_manager.get_async_session_context() as db:
        job = await ContentCoverRepository(db).get_job(job_id, for_update=True)
        if job is None:
            logger.warning("Cover job not found: %s", job_id)
            return
        if job.status in {"succeeded", "failed", "cancelled"}:
            return
        if job.status == "cancel_requested":
            job.status = "cancelled"
            job.error_code = "COVER_JOB_CANCELLED"
            job.error_message = "用户已取消任务"
            job.completed_at = utc_now_naive()
            cancelled_before_start = True
        else:
            job.status = "running"
            job.progress = 5
            job.started_at = job.started_at or utc_now_naive()
            job.error_code = None
            job.error_message = None
        await db.commit()

    if cancelled_before_start:
        await _emit(job_id, "end", {"status": "cancelled"})
        await clear_cancel_signal(job_id)
        await _notify_content_workflow(job_id)
        return

    await _emit(job_id, "metadata", {"job_id": job_id, "mode": job.mode})
    await _emit(job_id, "progress", {"status": "running", "progress": 5})
    try:
        hycanvas_snapshot = None
        if job.mode == "compose":
            outputs = await _run_compose(job)
        elif job.mode == "hycanvas":
            outputs, hycanvas_snapshot = await _run_hycanvas(job)
        elif job.mode == "editor_render":
            outputs = await _run_editor_render(job)
        elif job.mode == "poster_billboard":
            if (job.request_json or {}).get("enhance_with_image2"):
                image2_config = await _load_image2_config(job.owner_uid)
                async with image2_concurrency_limiter.slot(
                    IMAGE2_SHARED_OWNER_UID, image2_config.max_concurrent
                ):
                    outputs = await _run_poster_billboard(job, image2_config)
            else:
                outputs = await _run_poster_billboard(job)
        else:
            image2_config = await _load_image2_config(job.owner_uid)
            async with image2_concurrency_limiter.slot(IMAGE2_SHARED_OWNER_UID, image2_config.max_concurrent):
                outputs = await _run_image2(job, image2_config)
                outputs = await _refit_video_cover_outputs(job, outputs, image2_config)
        await _check_cancelled(job_id)
        await _set_job(job_id, status="saving", progress=92)
        await _check_cancelled(job_id)
        await _emit(job_id, "progress", {"status": "saving", "progress": 92})
        asset_ids = await _store_outputs(job, outputs)
        updated = await _set_job(
            job_id,
            status="succeeded",
            progress=100,
            result_json={
                **(job.result_json or {}),
                "asset_ids": asset_ids,
                **(
                    {"hycanvas_design_snapshot": {**hycanvas_snapshot, "cover_asset_id": asset_ids[0]}}
                    if hycanvas_snapshot
                    else {}
                ),
            },
            completed_at=utc_now_naive(),
        )
        if updated is not None and updated.status in {"cancel_requested", "cancelled"}:
            raise CoverJobCancelled
        await _emit(job_id, "result", {"asset_ids": asset_ids})
        await _emit(job_id, "end", {"status": "succeeded", "progress": 100})
        await _sync_video_cover(job_id, status="succeeded", asset_ids=asset_ids)
    except CoverJobCancelled:
        await _finish_cancelled(job_id)
    except (
        Image2Error,
        CoverRenderError,
        CoverEditorRenderError,
        TemplateReplicationError,
        PosterBillboardError,
    ) as exc:
        code = (
            exc.code
            if isinstance(exc, Image2Error)
            else "COVER_QUALITY_FAILED"
            if isinstance(exc, TemplateQualityError)
            else "COVER_QUALITY_FAILED"
            if isinstance(exc, PosterBillboardQualityError)
            else "COVER_RENDER_FAILED"
        )
        retryable = exc.retryable if isinstance(exc, Image2Error) else False
        updated = await _set_job(
            job_id,
            status="failed",
            error_code=code,
            error_message=str(exc),
            completed_at=utc_now_naive(),
        )
        if updated is not None and updated.status in {"cancel_requested", "cancelled"}:
            await _finish_cancelled(job_id)
            return
        await _emit(job_id, "error", {"code": code, "message": str(exc), "retryable": retryable})
        await _emit(job_id, "end", {"status": "failed"})
        await _sync_video_cover(job_id, status="failed", error_message=str(exc)[:500])
    except Exception as exc:
        logger.exception("Cover job failed: %s", job_id)
        updated = await _set_job(
            job_id,
            status="failed",
            error_code="COVER_WORKER_FAILED",
            error_message=str(exc)[:1000],
            completed_at=utc_now_naive(),
        )
        if updated is not None and updated.status in {"cancel_requested", "cancelled"}:
            await _finish_cancelled(job_id)
            return
        await _emit(job_id, "error", {"code": "COVER_WORKER_FAILED", "message": "封面任务执行失败"})
        await _emit(job_id, "end", {"status": "failed"})
        await _sync_video_cover(job_id, status="failed", error_message=str(exc)[:500])
    finally:
        await clear_cancel_signal(job_id)
        await _notify_content_workflow(job_id)
