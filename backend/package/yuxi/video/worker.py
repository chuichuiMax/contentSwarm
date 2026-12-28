"""视频任务：排队提交万相，短轮询，下载成片。不在一个 worker 任务里一直等待。"""

from __future__ import annotations

import asyncio
import hashlib
import io
import os
import tempfile
import uuid
from pathlib import Path

import httpx
from sqlalchemy import func, select

from yuxi.repositories.content_cover_repository import ContentCoverRepository
from yuxi.services.run_queue_service import get_arq_pool
from yuxi.storage.minio.client import get_minio_client
from yuxi.storage.postgres.manager import pg_manager
from yuxi.storage.postgres.models_content import ContentCoverAsset
from yuxi.storage.postgres.models_video import VideoAudio, VideoJob, VideoModel, VideoSetting
from yuxi.utils import logger
from yuxi.utils.datetime_utils import utc_now_naive
from yuxi.video.cover_overflow import VideoCoverOverflowError, next_video_cover_fonts_after_overflow
from yuxi.video.cover_overflow import VideoCoverOverflowError
from yuxi.video.qwen_image_client import QwenImageError, edit_image
from yuxi.video.subtitles import burn_subtitle_video
from yuxi.video.watermark import burn_gallery_watermark_video
from yuxi.video.service import (
    AUDIO_BUCKET,
    apply_cover_job_result,
    browser_playback_url,
    build_qwen_cover_prompt,
    charge_job_points,
    ensure_video_defaults,
    merge_video_job_result,
    release_job_points,
    video_cover_font_sizes,
)
from yuxi.video.wan_client import (
    WanError,
    audio_data_url,
    build_image_media,
    image_data_url,
    query_task,
    submit_reference_video,
    wan_can_fetch,
    without_cover_only_reference,
)

GLOBAL_LIMIT = 2
POLL_SECONDS = 15
DEFER_SECONDS = 20
COVER_BUCKET = os.getenv("CONTENT_COVER_BUCKET", "content-covers")
COVER_SIZE = (1080, 1920)


def _is_orphan_running(job: VideoJob) -> bool:
    """running 但尚未拿到万相 task_id，通常是 worker 中断后留下的脏状态。"""
    return job.status == "running" and not job.provider_task_id and int(job.progress or 0) <= 10


async def process_talking_prepare(ctx: dict, job_id: str) -> None:
    """口播自动准备：识图旁白 → 分镜 → 再入队万相提交。失败退回冻结积分。"""
    del ctx
    from fastapi import HTTPException

    from yuxi.video import talking

    try:
        async with pg_manager.get_async_session_context() as db:
            job = await db.get(VideoJob, job_id)
            if job is None or job.status != "preparing":
                return
            await talking.prepare_talking_job(db, job_id)
        pool = await get_arq_pool()
        await pool.enqueue_job("process_video_submit", job_id, _job_id=f"video-submit:{job_id}")
    except HTTPException as exc:
        detail = str(exc.detail) if exc.detail else "口播准备失败"
        await _fail_prepare(job_id, detail)
    except Exception as exc:
        logger.exception("talking prepare failed: %s", job_id)
        await _fail_prepare(job_id, f"口播准备失败：{exc}")


async def _fail_prepare(job_id: str, message: str) -> None:
    async with pg_manager.get_async_session_context() as db:
        job = await db.get(VideoJob, job_id)
        if job is None or job.status in {"succeeded", "failed", "cancelled"}:
            return
        job.status = "failed"
        job.error_message = message[:500]
        job.progress = 100
        request = dict(job.request_json or {})
        request["prepare_stage"] = "failed"
        job.request_json = request
        job.updated_at = utc_now_naive()
        await release_job_points(db, job, summary=f"口播准备失败，积分退回（{job.points} 分）")


async def process_video_submit(ctx: dict, job_id: str) -> None:
    del ctx
    async with pg_manager.get_async_session_context() as db:
        await ensure_video_defaults(db)
        job = await db.get(VideoJob, job_id)
        if job is None or job.provider_task_id:
            return
        if _is_orphan_running(job):
            job.status = "queued"
            job.progress = 0
            job.updated_at = utc_now_naive()
            await db.flush()
        if job.status != "queued":
            return
        running = (
            await db.scalar(
                select(func.count())
                .select_from(VideoJob)
                .where(
                    VideoJob.status == "running",
                    VideoJob.provider_task_id.is_not(None),
                )
            )
            or 0
        )
        mine = (
            await db.scalar(
                select(func.count())
                .select_from(VideoJob)
                .where(
                    VideoJob.status == "running",
                    VideoJob.provider_task_id.is_not(None),
                    VideoJob.owner_uid == job.owner_uid,
                )
            )
            or 0
        )
        if running >= GLOBAL_LIMIT or mine >= 1:
            should_wait = True
            model_payload = None
            request = {}
        else:
            should_wait = False
            job.status = "running"
            job.progress = 10
            job.updated_at = utc_now_naive()
            request = dict(job.request_json or {})
            model = await db.get(VideoModel, job.model_id)
            model_payload = (
                None
                if model is None
                else {
                    "api_key": (model.api_key or "").strip(),
                    "workspace_id": (model.workspace_id or "").strip(),
                    "region": model.region or "cn-beijing",
                    "provider": model.provider or "wan",
                    "base_url": (model.base_url or "").strip(),
                    "model_name": model.model_name,
                    "ready": model.connection_ready,
                }
            )
    if should_wait:
        await _defer("process_video_submit", job_id)
        return
    if model_payload is None or not model_payload["ready"]:
        missing = "网关地址" if (model_payload or {}).get("provider") == "keenlight" else "业务空间"
        await _fail(job_id, f"模型密钥或{missing}未配置")
        return
    if request.get("use_own_voice"):
        from fastapi import HTTPException

        from yuxi.video.own_voice import ensure_job_own_voice_audio

        try:
            request = await ensure_job_own_voice_audio(job_id)
        except HTTPException as exc:
            await _fail(job_id, str(exc.detail))
            return
        except Exception:
            logger.exception("talking own voice synth failed: %s", job_id)
            await _fail(job_id, "本人声音准备失败，请稍后重试")
            return
    try:
        storage = get_minio_client()
        images = request.get("images") or []
        image_urls = await _reference_image_urls(storage, images)
        cover_id = str((request.get("cover") or {}).get("image_id") or "")
        cover_index = next((index for index, image in enumerate(images) if image.get("id") == cover_id), None)
        media = build_image_media(
            without_cover_only_reference(
                [(image.get("role") or "reference", url) for image, url in zip(images, image_urls, strict=True)],
                cover_index=cover_index,
            )
        )
        prompt = request.get("provider_prompt") or request.get("prompt") or ""
        model_name = request.get("model_name") or model_payload["model_name"]
        extra_parameters = None
        voice_mode = str(request.get("own_voice_mode") or "")
        if request.get("use_own_voice") and voice_mode in {"clone_drive", "reference_timbre"}:
            audio_meta = (
                request.get("narration_audio") if voice_mode == "clone_drive" else request.get("reference_audio")
            )
            media.append(
                {
                    "type": "reference_audio",
                    "url": await _reference_audio_url(storage, audio_meta if isinstance(audio_meta, dict) else {}),
                }
            )
            if "happywan" in str(model_name or "").strip().lower():
                extra_parameters = {"reference_task_type": "reference"}
        provider_audio = (
            bool(request.get("provider_audio")) or str(request.get("audio_mode") or "").strip().lower() == "auto"
        )
        task_id = await submit_reference_video(
            api_key=model_payload["api_key"],
            workspace_id=model_payload["workspace_id"],
            region=model_payload["region"],
            provider=model_payload["provider"],
            base_url=model_payload["base_url"],
            model_name=model_name,
            prompt=prompt,
            media=media,
            duration=int((request.get("options") or {}).get("duration") or 5),
            ratio=str((request.get("options") or {}).get("aspect") or "9:16"),
            resolution=str((request.get("options") or {}).get("clarity") or "720P"),
            audio=provider_audio,
            extra_parameters=extra_parameters,
        )
    except WanError as exc:
        if exc.retryable:
            await _requeue(job_id)
            await _defer("process_video_submit", job_id)
            return
        await _fail(job_id, str(exc))
        return
    except Exception as exc:
        logger.exception("video submit failed: %s", job_id)
        await _fail(job_id, str(exc))
        return

    async with pg_manager.get_async_session_context() as db:
        job = await db.get(VideoJob, job_id)
        if job is None:
            return
        # 先 flush 列字段，再 merge JSON；避免 merge 内 refresh 丢掉未落库的 ORM 改动
        job.provider_task_id = task_id
        job.progress = 40
        job.updated_at = utc_now_naive()
        await db.flush()
        outbound = {
            "model": request.get("model_name"),
            "prompt": request.get("prompt"),
            "image_ids": request.get("image_ids"),
            "parameters": {
                "resolution": (request.get("options") or {}).get("clarity"),
                "ratio": (request.get("options") or {}).get("aspect"),
                "duration": (request.get("options") or {}).get("duration"),
                "audio": provider_audio,
            },
            "provider_task_id": task_id,
            "own_voice_mode": request.get("own_voice_mode") or "",
            "reference_audio": bool(
                request.get("use_own_voice")
                and str(request.get("own_voice_mode") or "") in {"clone_drive", "reference_timbre"}
            ),
        }
        await merge_video_job_result(db, job_id, {"outbound": outbound})
    await _defer("process_video_poll", job_id, seconds=POLL_SECONDS)


async def process_video_poll(ctx: dict, job_id: str) -> None:
    del ctx
    async with pg_manager.get_async_session_context() as db:
        await ensure_video_defaults(db)
        job = await db.get(VideoJob, job_id)
        if job is None or job.status in {"succeeded", "failed", "cancelled"} or not job.provider_task_id:
            return
        model = await db.get(VideoModel, job.model_id)
        task_id = job.provider_task_id
        request = dict(job.request_json or {})
        model_payload = (
            None
            if model is None
            else {
                "api_key": (model.api_key or "").strip(),
                "workspace_id": (model.workspace_id or "").strip(),
                "region": model.region or "cn-beijing",
                "provider": model.provider or "wan",
                "base_url": (model.base_url or "").strip(),
            }
        )
    if model_payload is None:
        await _fail(job_id, "视频模型已删除")
        return
    try:
        output = await query_task(
            api_key=model_payload["api_key"],
            workspace_id=model_payload["workspace_id"],
            region=model_payload["region"],
            provider=model_payload["provider"],
            base_url=model_payload["base_url"],
            task_id=task_id,
        )
    except WanError as exc:
        if exc.retryable:
            await _defer("process_video_poll", job_id, seconds=POLL_SECONDS)
            return
        await _fail(job_id, str(exc))
        return
    except (httpx.HTTPError, OSError):
        logger.exception("video poll failed: %s", job_id)
        await _fail(job_id, "查询视频进度失败：无法连接视频服务，请稍后重新生成")
        return
    except Exception:
        logger.exception("video poll failed: %s", job_id)
        await _fail(job_id, "查询视频进度失败，请稍后重新生成")
        return
    status = str(output.get("task_status") or "")
    if status in {"PENDING", "RUNNING"}:
        await _defer("process_video_poll", job_id, seconds=POLL_SECONDS)
        return
    if status != "SUCCEEDED":
        await _fail(job_id, output.get("message") or f"万相任务结束：{status or 'UNKNOWN'}")
        return
    async with pg_manager.get_async_session_context() as db:
        job = await db.get(VideoJob, job_id)
        if job is None or job.status in {"succeeded", "failed", "cancelled"}:
            return
        if not (job.result_json or {}).get("finalizing"):
            job.progress = 80
            await merge_video_job_result(db, job_id, {"finalizing": True})
    video_url = output.get("video_url")
    if not video_url:
        await _fail(job_id, "万相没有返回视频地址")
        return
    try:
        stored = await _store_video(job_id, video_url, request)
    except Exception as exc:
        logger.exception("video download failed: %s", job_id)
        await _fail(job_id, f"下载成片失败：{exc}")
        return
    try:
        async with pg_manager.get_async_session_context() as db:
            job = await db.get(VideoJob, job_id)
            if job is None:
                return
            job.status = "succeeded"
            job.progress = 100
            job.updated_at = utc_now_naive()
            await merge_video_job_result(db, job_id, stored)
            title = "口播视频" if request.get("kind") == "talking" else "视频生产"
            await charge_job_points(db, job, summary=f"{title}完成，扣除 {job.points} 分")
    except Exception:
        logger.exception("video finalize failed: %s", job_id)
        await _defer("process_video_poll", job_id, seconds=POLL_SECONDS)
        return


async def _reference_audio_url(storage, audio: dict) -> str:
    bucket_name = str(audio.get("bucket_name") or "")
    object_name = str(audio.get("object_name") or "")
    if not bucket_name or not object_name:
        raise WanError("口播任务缺少参考音频")
    signed = await asyncio.to_thread(storage.get_presigned_url, bucket_name, object_name, 1)
    if wan_can_fetch(signed):
        return signed
    data = await storage.adownload_file(bucket_name, object_name)
    return audio_data_url(data, object_name)


async def _reference_image_urls(storage, images: list[dict]) -> list[str]:
    urls = []
    for image in images:
        signed = await asyncio.to_thread(storage.get_presigned_url, image["bucket_name"], image["object_name"], 1)
        if wan_can_fetch(signed):
            urls.append(signed)
            continue
        data = await storage.adownload_file(image["bucket_name"], image["object_name"])
        urls.append(image_data_url(data, image.get("object_name") or "image.webp"))
    return urls


async def _store_video(job_id: str, video_url: str, request: dict) -> dict:
    async with httpx.AsyncClient(timeout=180, follow_redirects=True) as client:
        response = await client.get(video_url)
        response.raise_for_status()
        video_bytes = response.content
    muxed = False
    narration_audio = request.get("narration_audio") if isinstance(request.get("narration_audio"), dict) else {}
    voice_mode = str(request.get("own_voice_mode") or "")
    if request.get("use_own_voice") and voice_mode in {"", "clone_mux"}:
        video_bytes, muxed = await _mux_narration(video_bytes, narration_audio)
        if not muxed:
            raise RuntimeError("本人配音没有混入成片")
    else:
        audio_id = request.get("audio_id")
        if audio_id:
            video_bytes, muxed = await _mux_audio(video_bytes, str(audio_id))
    burned_watermark = False
    if request.get("kind") != "talking":
        flags = [bool(item) for item in ((request.get("watermark") or {}).get("image_flags") or [])]
        if any(flags):
            video_bytes = await asyncio.to_thread(burn_gallery_watermark_video, video_bytes, flags)
            burned_watermark = True
    subtitle = request.get("subtitle") if isinstance(request.get("subtitle"), dict) else {}
    style = subtitle.get("style") if isinstance(subtitle.get("style"), dict) else None
    burned_subtitle = False
    if subtitle.get("enabled") and str(subtitle.get("text") or "").strip() and style:
        lines = [str(item).strip() for item in (subtitle.get("lines") or []) if str(item).strip()]
        raw_weights = subtitle.get("weights")
        weights = [float(item) for item in raw_weights] if isinstance(raw_weights, list) and raw_weights else None
        video_bytes = await asyncio.to_thread(
            burn_subtitle_video,
            video_bytes,
            str(subtitle.get("text") or ""),
            style,
            lines or None,
            weights,
        )
        burned_subtitle = True
    object_name = f"video-results/{job_id}.mp4"
    storage = get_minio_client()
    await storage.aupload_file(AUDIO_BUCKET, object_name, video_bytes, "video/mp4")
    playback_url = await asyncio.to_thread(browser_playback_url, AUDIO_BUCKET, object_name, 7)
    return {
        "bucket_name": AUDIO_BUCKET,
        "object_name": object_name,
        "playback_url": playback_url,
        "audio_muxed": muxed,
        "burned_subtitle": burned_subtitle,
        "burned_watermark": burned_watermark,
    }


async def _mux_audio(video_bytes: bytes, audio_id: str) -> tuple[bytes, bool]:
    async with pg_manager.get_async_session_context() as db:
        audio = await db.get(VideoAudio, audio_id)
        if audio is None:
            return video_bytes, False
        storage = get_minio_client()
        audio_bytes = await storage.adownload_file(audio.bucket_name, audio.object_name)
    with tempfile.TemporaryDirectory() as folder:
        video_path = Path(folder) / "video.mp4"
        audio_path = Path(folder) / "audio.bin"
        output_path = Path(folder) / "out.mp4"
        video_path.write_bytes(video_bytes)
        audio_path.write_bytes(audio_bytes)
        command = [
            "ffmpeg",
            "-y",
            "-i",
            str(video_path),
            "-stream_loop",
            "-1",
            "-i",
            str(audio_path),
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-shortest",
            "-movflags",
            "+faststart",
            str(output_path),
        ]
        process = await asyncio.create_subprocess_exec(
            *command, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
        )
        _, stderr = await process.communicate()
        if process.returncode != 0 or not output_path.exists():
            logger.warning("video audio mux skipped: %s", stderr.decode("utf-8", errors="ignore")[-400:])
            return video_bytes, False
        return output_path.read_bytes(), True


async def _mux_narration(video_bytes: bytes, narration_audio: dict) -> tuple[bytes, bool]:
    bucket_name = str(narration_audio.get("bucket_name") or "")
    object_name = str(narration_audio.get("object_name") or "")
    if not bucket_name or not object_name:
        return video_bytes, False
    storage = get_minio_client()
    audio_bytes = await storage.adownload_file(bucket_name, object_name)
    with tempfile.TemporaryDirectory() as folder:
        video_path = Path(folder) / "video.mp4"
        audio_path = Path(folder) / "narration.wav"
        output_path = Path(folder) / "out.mp4"
        video_path.write_bytes(video_bytes)
        audio_path.write_bytes(audio_bytes)
        command = [
            "ffmpeg",
            "-y",
            "-i",
            str(video_path),
            "-i",
            str(audio_path),
            "-filter_complex",
            "[1:a]apad[a]",
            "-map",
            "0:v:0",
            "-map",
            "[a]",
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-shortest",
            "-movflags",
            "+faststart",
            str(output_path),
        ]
        process = await asyncio.create_subprocess_exec(
            *command, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
        )
        _, stderr = await process.communicate()
        if process.returncode != 0 or not output_path.exists():
            logger.warning("talking own voice mux failed: %s", stderr.decode("utf-8", errors="ignore")[-400:])
            return video_bytes, False
        return output_path.read_bytes(), True


async def _mux_narration(video_bytes: bytes, narration_audio: dict) -> tuple[bytes, bool]:
    bucket_name = str(narration_audio.get("bucket_name") or "")
    object_name = str(narration_audio.get("object_name") or "")
    if not bucket_name or not object_name:
        return video_bytes, False
    storage = get_minio_client()
    audio_bytes = await storage.adownload_file(bucket_name, object_name)
    with tempfile.TemporaryDirectory() as folder:
        video_path = Path(folder) / "video.mp4"
        audio_path = Path(folder) / "narration.wav"
        output_path = Path(folder) / "out.mp4"
        video_path.write_bytes(video_bytes)
        audio_path.write_bytes(audio_bytes)
        command = [
            "ffmpeg",
            "-y",
            "-i",
            str(video_path),
            "-i",
            str(audio_path),
            "-filter_complex",
            "[1:a]apad[a]",
            "-map",
            "0:v:0",
            "-map",
            "[a]",
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-shortest",
            "-movflags",
            "+faststart",
            str(output_path),
        ]
        process = await asyncio.create_subprocess_exec(
            *command, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
        )
        _, stderr = await process.communicate()
        if process.returncode != 0 or not output_path.exists():
            logger.warning("talking own voice mux failed: %s", stderr.decode("utf-8", errors="ignore")[-400:])
            return video_bytes, False
        return output_path.read_bytes(), True


async def _fail(job_id: str, message: str) -> None:
    async with pg_manager.get_async_session_context() as db:
        job = await db.get(VideoJob, job_id)
        if job is None or job.status in {"succeeded", "failed", "cancelled"}:
            return
        job.status = "failed"
        job.error_message = message[:500]
        job.progress = 100
        job.updated_at = utc_now_naive()
        title = "口播视频" if (job.request_json or {}).get("kind") == "talking" else "视频生产"
        if job.provider_task_id:
            await charge_job_points(db, job, summary=f"{title}失败，积分不退回（{job.points} 分）")
        else:
            await release_job_points(db, job, summary=f"{title}失败，未提交模型，积分退回（{job.points} 分）")


async def _requeue(job_id: str) -> None:
    async with pg_manager.get_async_session_context() as db:
        job = await db.get(VideoJob, job_id)
        if job is None or job.provider_task_id:
            return
        job.status = "queued"
        job.updated_at = utc_now_naive()


async def _defer(function_name: str, job_id: str, seconds: int = DEFER_SECONDS) -> None:
    pool = await get_arq_pool()
    await pool.enqueue_job(
        function_name,
        job_id,
        _defer_by=seconds,
        _job_id=f"{function_name}:{job_id}:{uuid.uuid4().hex[:8]}",
    )


def _fit_cover_png(raw: bytes, size: tuple[int, int] = COVER_SIZE) -> tuple[bytes, int, int]:
    from PIL import Image

    image = Image.open(io.BytesIO(raw)).convert("RGB")
    target_w, target_h = size
    scale = max(target_w / image.width, target_h / image.height)
    resized = image.resize(
        (max(1, round(image.width * scale)), max(1, round(image.height * scale))), Image.Resampling.LANCZOS
    )
    left = max(0, (resized.width - target_w) // 2)
    top = max(0, (resized.height - target_h) // 2)
    cropped = resized.crop((left, top, left + target_w, top + target_h))
    buffer = io.BytesIO()
    cropped.save(buffer, format="PNG", optimize=True)
    return buffer.getvalue(), target_w, target_h


async def _mark_cover_failed(video_job_id: str, cover_job_id: str, error_message: str) -> None:
    async with pg_manager.get_async_session_context() as db:
        await apply_cover_job_result(
            db,
            video_job_id=video_job_id,
            cover_job_id=cover_job_id,
            status="failed",
            error_message=error_message[:500],
        )


async def process_video_qwen_cover(ctx: dict, video_job_id: str) -> None:
    """用视频配置中的 Qwen-Image 备用模型生成视频封面。"""
    del ctx
    async with pg_manager.get_async_session_context() as db:
        job = await db.get(VideoJob, video_job_id)
        if job is None:
            return
        cover = dict((job.result_json or {}).get("cover") or {})
        cover_job_id = str(cover.get("job_id") or f"vqcover_{uuid.uuid4().hex[:16]}")
        if cover.get("status") == "succeeded":
            return
        request_cover = dict((job.request_json or {}).get("cover") or {})
        # 先读配置和底图，再改任务行。视频提交会锁配置表，反过来会和封面互相死锁。
        setting = await db.get(VideoSetting, "default")
        asset_id = str(cover.get("source_asset_id") or request_cover.get("asset_id") or "").strip()
        source = await db.get(ContentCoverAsset, asset_id) if asset_id else None
        owner_uid = job.owner_uid
        cover["status"] = "running"
        cover["provider"] = "qwen-image"
        cover["error_message"] = None
        cover["job_id"] = cover_job_id
        await merge_video_job_result(db, video_job_id, {"cover": cover})
        if setting is None or not str(setting.cover_api_key or "").strip():
            await apply_cover_job_result(
                db,
                video_job_id=video_job_id,
                cover_job_id=cover_job_id,
                status="failed",
                error_message="视频备用封面模型尚未配置",
            )
            return
        if source is None:
            await apply_cover_job_result(
                db,
                video_job_id=video_job_id,
                cover_job_id=cover_job_id,
                status="failed",
                error_message="封面底图不可用" if not asset_id else "封面底图不存在",
            )
            return
        prepared = {
            "api_key": str(setting.cover_api_key or ""),
            "workspace_id": str(setting.cover_workspace_id or ""),
            "region": str(setting.cover_region or "cn-beijing"),
            "model_name": str(setting.cover_model_name or "qwen-image-3.0"),
            "bucket_name": source.bucket_name,
            "object_name": source.object_name or "cover.png",
            "prompt_body": str(request_cover.get("prompt_body") or ""),
            "title": str(request_cover.get("title") or ""),
            "subtitle": str(request_cover.get("subtitle") or ""),
        }

    storage = get_minio_client()
    try:
        source_bytes = await storage.adownload_file(prepared["bucket_name"], prepared["object_name"])
        title_px, subtitle_px = video_cover_font_sizes(title=prepared["title"], subtitle=prepared["subtitle"])
        if title_px < 40 or subtitle_px < 40:
            raise VideoCoverOverflowError("封面文字按比例缩小后仍小于 40 号，无法生成")
        prompt = build_qwen_cover_prompt(
            prompt_body=prepared["prompt_body"],
            title=prepared["title"],
            subtitle=prepared["subtitle"],
            title_px=title_px,
            subtitle_px=subtitle_px,
        )
        raw = await edit_image(
            api_key=prepared["api_key"],
            workspace_id=prepared["workspace_id"],
            region=prepared["region"],
            model_name=prepared["model_name"],
            prompt=prompt,
            image_bytes=source_bytes,
            object_name=prepared["object_name"],
            size=f"{COVER_SIZE[0]}x{COVER_SIZE[1]}",
        )
        png_bytes, width, height = await asyncio.to_thread(_fit_cover_png, raw)
        out_id = f"cca_{uuid.uuid4().hex}"
        object_name = f"content-covers/{owner_uid}/video/{video_job_id}/{out_id}.png"
        uploaded = await storage.aupload_file(
            bucket_name=COVER_BUCKET,
            object_name=object_name,
            data=png_bytes,
            content_type="image/png",
        )
    except QwenImageError as exc:
        logger.exception("video qwen cover failed: %s", video_job_id)
        await _mark_cover_failed(video_job_id, cover_job_id, str(exc))
        return
    except VideoCoverOverflowError as exc:
        logger.warning("video qwen cover text overflow: %s", video_job_id)
        await _mark_cover_failed(video_job_id, cover_job_id, str(exc))
        return
    except Exception as exc:
        logger.exception("video qwen cover unexpected failure: %s", video_job_id)
        await _mark_cover_failed(video_job_id, cover_job_id, f"Qwen-Image 封面生成失败：{exc}")
        return

    async with pg_manager.get_async_session_context() as db:
        asset = await ContentCoverRepository(db).create_asset(
            id=out_id,
            owner_uid=owner_uid,
            tenant_id=None,
            content_task_id=None,
            role="output",
            original_file_name=f"video-cover-{video_job_id}.png",
            content_type="image/png",
            file_size=len(png_bytes),
            image_width=width,
            image_height=height,
            sha256=hashlib.sha256(png_bytes).hexdigest(),
            bucket_name=uploaded.bucket_name,
            object_name=uploaded.object_name,
            metadata_json={
                "source": "video_production",
                "provider": "qwen-image",
                "video_job_id": video_job_id,
                "cover_job_id": cover_job_id,
                "model": prepared["model_name"],
            },
        )
        await apply_cover_job_result(
            db,
            video_job_id=video_job_id,
            cover_job_id=cover_job_id,
            status="succeeded",
            asset_ids=[asset.id],
        )
