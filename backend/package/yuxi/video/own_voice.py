"""口播本人声音：保存声纹、按模型选择克隆旁白或参考音色。"""

from __future__ import annotations

import asyncio
import tempfile
import uuid
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from yuxi.storage.minio.client import get_minio_client
from yuxi.storage.postgres.models_video import VideoJob, VideoModel, VideoUserVoice
from yuxi.utils.datetime_utils import utc_now_naive
from yuxi.video.service import AUDIO_BUCKET, _new_id, browser_playback_url
from yuxi.video.talking import storyboard_subtitle_cues
from yuxi.video.voice_clone import (
    TARGET_MODEL,
    VoiceCloneError,
    create_cloned_voice,
    synthesize_cloned_speech,
    wait_cloned_voice_ready,
)

MAX_VOICE_BYTES = 10 * 1024 * 1024
MIN_VOICE_SECONDS = 8
MAX_VOICE_SECONDS = 30
ALLOWED_SUFFIXES = {".wav", ".mp3", ".m4a"}
WAN_CLONE_MAX_SECONDS = 15
WAN_REFERENCE_MAX_SECONDS = 15
HAPPYWAN_CLONE_MAX_SECONDS = 45
HAPPYWAN_REFERENCE_MAX_SECONDS = 45
MODE_CLONE_MUX = "clone_mux"
MODE_CLONE_DRIVE = "clone_drive"
MODE_REFERENCE_TIMBRE = "reference_timbre"
ACTIVE_VOICE_JOB_STATUSES = ("preparing", "queued", "running")


def is_happywan_model(model_name: str) -> bool:
    return "happywan" in str(model_name or "").strip().lower()


def clone_drive_max_seconds(model_name: str) -> int:
    return HAPPYWAN_CLONE_MAX_SECONDS if is_happywan_model(model_name) else WAN_CLONE_MAX_SECONDS


def own_voice_mode(*, model_name: str, duration_seconds: int, use_likeness: bool) -> str:
    """画外音始终克隆后混音；本人形象在模型克隆上限内驱动口型，超出后用参考音色。"""
    if not use_likeness:
        return MODE_CLONE_MUX
    if int(duration_seconds or 0) <= clone_drive_max_seconds(model_name):
        return MODE_CLONE_DRIVE
    return MODE_REFERENCE_TIMBRE


def own_voice_uses_model_audio(mode: str) -> bool:
    return mode in {MODE_CLONE_DRIVE, MODE_REFERENCE_TIMBRE}


def reference_audio_limit(model_name: str) -> int:
    return HAPPYWAN_REFERENCE_MAX_SECONDS if is_happywan_model(model_name) else WAN_REFERENCE_MAX_SECONDS


def with_own_voice_prompt(prompt: str, *, mode: str, model_name: str) -> str:
    text = str(prompt or "").rstrip()
    if mode == MODE_CLONE_DRIVE:
        if is_happywan_model(model_name):
            extra = "出镜人说话时直接使用@音频1的音轨，口型与@音频1同步，不要另配其他声音，不要改台词。"
        else:
            extra = (
                "音频1是出镜人要亲口说出的完整台词。人物按音频1说话，口型与音频1同步，"
                "全程保持音频1的音色，不要另配其他声音。"
            )
    elif mode == MODE_REFERENCE_TIMBRE:
        label = "@音频1" if is_happywan_model(model_name) else "音频1"
        extra = (
            f"出镜人的说话音色参考{label}，不要复述{label}里的原台词，按分镜台词讲解，口型同步。"
            "语速稍快、连贯，不要拖腔。"
        )
    else:
        return text
    return f"{text}\n{extra}" if text else extra


def _is_silent_spoken_line(line: str) -> bool:
    compact = str(line or "").strip().strip("（）()【】[]「」\"' ")
    return compact in {"无", "静默", "静默收尾", "无，静默收尾", "无,静默收尾"} or "静默收尾" in compact


def spoken_text(script: str, narration: str) -> str:
    lines = []
    for line, _weight in storyboard_subtitle_cues(script):
        if _is_silent_spoken_line(line):
            continue
        spoken = str(line or "").strip().rstrip("。．. ")
        if spoken:
            lines.append(spoken)
    text = "。".join(lines) if lines else str(narration or "").strip()
    text = text.replace("\n", "").strip()
    if not text:
        raise HTTPException(status_code=400, detail="没有可朗读的旁白")
    return text


def _suffix(filename: str) -> str:
    suffix = Path(filename or "").suffix.lower()
    if suffix not in ALLOWED_SUFFIXES:
        raise HTTPException(status_code=400, detail="请上传 wav、mp3 或 m4a 录音")
    return suffix


async def _audio_seconds(data: bytes, suffix: str) -> float:
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / f"sample{suffix}"
        path.write_bytes(data)
        process = await asyncio.create_subprocess_exec(
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "csv=p=0",
            str(path),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, _stderr = await process.communicate()
    try:
        seconds = float((stdout or b"").decode("utf-8").strip() or "0")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="这段录音无法读取时长") from exc
    if process.returncode != 0 or seconds <= 0:
        raise HTTPException(status_code=400, detail="这段录音无法读取时长")
    return seconds


async def _reference_wav(data: bytes, suffix: str, max_seconds: float) -> bytes:
    with tempfile.TemporaryDirectory() as folder:
        source = Path(folder) / f"sample{suffix}"
        output = Path(folder) / "reference.wav"
        source.write_bytes(data)
        process = await asyncio.create_subprocess_exec(
            "ffmpeg",
            "-y",
            "-i",
            str(source),
            "-t",
            str(max_seconds),
            "-acodec",
            "pcm_s16le",
            str(output),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        _stdout, stderr = await process.communicate()
        if process.returncode != 0 or not output.exists():
            detail = stderr.decode("utf-8", errors="ignore")[-200:]
            raise HTTPException(status_code=400, detail=f"参考录音无法处理：{detail or '转换失败'}")
        return output.read_bytes()


async def _wan_credentials(db: AsyncSession) -> tuple[str, str, str]:
    model = (
        (
            await db.execute(
                select(VideoModel).where(VideoModel.enabled.is_(True)).order_by(VideoModel.sort_order).limit(1)
            )
        )
        .scalars()
        .first()
    )
    if model is None or (model.provider or "wan") != "wan":
        raise HTTPException(status_code=400, detail="本人声音需要已启用的万相视频模型")
    api_key = (model.api_key or "").strip()
    workspace_id = (model.workspace_id or "").strip()
    if not api_key or not workspace_id:
        raise HTTPException(status_code=400, detail="视频模型还没有配置密钥或业务空间")
    return api_key, workspace_id, model.region or "cn-beijing"


def voice_snapshot(row: VideoUserVoice) -> dict:
    return {
        "id": row.id,
        "name": row.name,
        "bucket_name": row.bucket_name,
        "object_name": row.object_name,
        "voice_id": row.voice_id,
        "target_model": row.target_model,
        "duration_seconds": float(row.duration_seconds or 0),
    }


async def list_user_voices(db: AsyncSession, *, owner_uid: str) -> list[dict]:
    rows = (
        (
            await db.execute(
                select(VideoUserVoice)
                .where(VideoUserVoice.owner_uid == owner_uid)
                .order_by(VideoUserVoice.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    items = []
    for row in rows:
        item = row.to_dict()
        try:
            item["preview_url"] = browser_playback_url(row.bucket_name, row.object_name)
        except Exception:
            item["preview_url"] = ""
        items.append(item)
    return items


async def save_user_voice(
    db: AsyncSession,
    *,
    owner_uid: str,
    data: bytes,
    filename: str,
) -> dict:
    if not data:
        raise HTTPException(status_code=400, detail="请上传一段本人说话录音")
    if len(data) > MAX_VOICE_BYTES:
        raise HTTPException(status_code=400, detail="录音不能超过 10MB")
    suffix = _suffix(filename)
    seconds = await _audio_seconds(data, suffix)
    if seconds < MIN_VOICE_SECONDS:
        raise HTTPException(status_code=400, detail="请上传 8 到 30 秒的本人说话录音")
    if seconds > MAX_VOICE_SECONDS:
        data = await _reference_wav(data, suffix, MAX_VOICE_SECONDS)
        suffix = ".wav"
        filename = f"{Path(filename).stem or 'voice'}.wav"
        seconds = await _audio_seconds(data, suffix)
        if seconds < MIN_VOICE_SECONDS:
            raise HTTPException(status_code=400, detail="请上传 8 到 30 秒的本人说话录音")
    api_key, workspace_id, region = await _wan_credentials(db)
    prefix = uuid.uuid4().hex[:8]
    try:
        voice_id = await create_cloned_voice(
            api_key=api_key,
            workspace_id=workspace_id,
            region=region,
            prefix=prefix,
            audio=data,
            filename=filename,
        )
        await wait_cloned_voice_ready(
            api_key=api_key,
            workspace_id=workspace_id,
            region=region,
            voice_id=voice_id,
        )
    except VoiceCloneError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    object_name = f"video-own-voice/{owner_uid}/{uuid.uuid4().hex}{suffix}"
    mime = {".wav": "audio/wav", ".mp3": "audio/mpeg", ".m4a": "audio/mp4"}[suffix]
    storage = get_minio_client()
    await storage.aupload_file(AUDIO_BUCKET, object_name, data, mime)
    row = VideoUserVoice(
        id=_new_id("vvoice"),
        owner_uid=owner_uid,
        name=(Path(filename).stem or "本人声纹")[:120],
        bucket_name=AUDIO_BUCKET,
        object_name=object_name,
        voice_id=voice_id,
        target_model=TARGET_MODEL,
        duration_seconds=round(seconds, 2),
        created_at=utc_now_naive(),
    )
    db.add(row)
    await db.flush()
    item = row.to_dict()
    item["preview_url"] = browser_playback_url(row.bucket_name, row.object_name)
    return item


async def resolve_own_voice(db: AsyncSession, *, owner_uid: str, payload: dict) -> dict | None:
    if not payload.get("use_own_voice"):
        return None
    from yuxi.video.talking import own_voice_requested

    await own_voice_requested(db, payload)
    voice_pk = str(payload.get("own_voice_id") or "").strip()
    if not voice_pk:
        raise HTTPException(status_code=400, detail="请选择一条本人声纹")
    row = await db.get(VideoUserVoice, voice_pk)
    if row is None or row.owner_uid != owner_uid:
        raise HTTPException(status_code=400, detail="这条声纹不存在，请重新选择")
    return voice_snapshot(row)


async def delete_user_voice(db: AsyncSession, *, owner_uid: str, voice_pk: str) -> None:
    row = await db.get(VideoUserVoice, voice_pk)
    if row is None or row.owner_uid != owner_uid:
        raise HTTPException(status_code=404, detail="这条声纹不存在")
    busy = (
        await db.execute(
            select(VideoJob.id)
            .where(
                VideoJob.owner_uid == owner_uid,
                VideoJob.status.in_(ACTIVE_VOICE_JOB_STATUSES),
                VideoJob.request_json["own_voice"]["id"].as_string() == voice_pk,
            )
            .limit(1)
        )
    ).first()
    if busy:
        raise HTTPException(status_code=400, detail="这条声纹正在用于生成中的视频，请等任务结束后再删除")
    bucket_name = row.bucket_name
    object_name = row.object_name
    await db.delete(row)
    await db.flush()
    storage = get_minio_client()
    await storage.adelete_file(bucket_name, object_name)


def _job_own_voice_mode(request: dict) -> str:
    mode = str(request.get("own_voice_mode") or "").strip()
    if mode in {MODE_CLONE_MUX, MODE_CLONE_DRIVE, MODE_REFERENCE_TIMBRE}:
        return mode
    return own_voice_mode(
        model_name=str(request.get("model_name") or ""),
        duration_seconds=int(float((request.get("options") or {}).get("duration") or 0)),
        use_likeness=bool(request.get("use_likeness")),
    )


async def _prepare_job_reference_audio(request: dict, *, job_id: str) -> dict:
    own_voice = request.get("own_voice") if isinstance(request.get("own_voice"), dict) else {}
    bucket_name = str(own_voice.get("bucket_name") or "")
    object_name = str(own_voice.get("object_name") or "")
    if not bucket_name or not object_name:
        raise HTTPException(status_code=400, detail="口播任务缺少本人录音")
    storage = get_minio_client()
    sample = await storage.adownload_file(bucket_name, object_name)
    model_name = str(request.get("model_name") or "")
    limit = reference_audio_limit(model_name)
    wav = await _reference_wav(sample, _suffix(object_name), float(limit))
    seconds = await _audio_seconds(wav, ".wav")
    minimum = 2 if is_happywan_model(model_name) else 1
    if seconds < minimum:
        raise HTTPException(status_code=400, detail="参考录音太短，请换一段本人说话")
    if len(wav) > 15 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="参考录音超过 15MB，请换一段更短的录音")
    stored_name = f"video-own-voice/jobs/{job_id}-ref.wav"
    await storage.aupload_file(AUDIO_BUCKET, stored_name, wav, "audio/wav")
    request["reference_audio"] = {
        "bucket_name": AUDIO_BUCKET,
        "object_name": stored_name,
        "duration_seconds": round(seconds, 2),
    }
    return request


async def ensure_job_own_voice_audio(job_id: str) -> dict:
    """提交模型前准备本人声音。克隆路径合成旁白；参考音色只裁出本人录音。"""
    from yuxi.storage.postgres.manager import pg_manager

    async with pg_manager.get_async_session_context() as db:
        job = await db.get(VideoJob, job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="口播任务不存在")
        request = dict(job.request_json or {})
        if not request.get("use_own_voice"):
            return request
        mode = _job_own_voice_mode(request)
        request["own_voice_mode"] = mode
        if mode == MODE_REFERENCE_TIMBRE:
            existing = request.get("reference_audio") if isinstance(request.get("reference_audio"), dict) else {}
            if existing.get("object_name"):
                request["provider_audio"] = True
                job.request_json = request
                job.updated_at = utc_now_naive()
                await db.flush()
                return request
            request = await _prepare_job_reference_audio(request, job_id=job_id)
            request["provider_audio"] = True
            job.request_json = request
            job.updated_at = utc_now_naive()
            await db.flush()
            return request
        existing = request.get("narration_audio") if isinstance(request.get("narration_audio"), dict) else {}
        if existing.get("object_name"):
            request["provider_audio"] = own_voice_uses_model_audio(mode)
            job.request_json = request
            job.updated_at = utc_now_naive()
            await db.flush()
            return request
        own_voice = request.get("own_voice") if isinstance(request.get("own_voice"), dict) else {}
        voice_id = str(own_voice.get("voice_id") or "").strip()
        if not voice_id:
            raise HTTPException(status_code=400, detail="口播任务缺少本人声纹")
        text = spoken_text(str(request.get("script") or ""), str(request.get("narration") or ""))
        model = await db.get(VideoModel, job.model_id)
        if model is None or (model.provider or "wan") != "wan":
            raise HTTPException(status_code=400, detail="本人声音需要已启用的万相视频模型")
        api_key = (model.api_key or "").strip()
        workspace_id = (model.workspace_id or "").strip()
        region = model.region or "cn-beijing"
        try:
            audio = await synthesize_cloned_speech(
                api_key=api_key,
                workspace_id=workspace_id,
                region=region,
                voice_id=voice_id,
                text=text,
            )
        except VoiceCloneError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        seconds = await _audio_seconds(audio, ".wav")
        video_seconds = float((request.get("options") or {}).get("duration") or 0)
        if mode == MODE_CLONE_DRIVE:
            model_name = str(request.get("model_name") or "")
            minimum = 2 if is_happywan_model(model_name) else 1
            maximum = clone_drive_max_seconds(model_name)
            if seconds < minimum or seconds > maximum:
                raise HTTPException(
                    status_code=400,
                    detail=f"本人配音需要在 {minimum} 到 {maximum} 秒内，请缩短旁白后再生成",
                )
        elif video_seconds > 0 and seconds > video_seconds + 1:
            raise HTTPException(status_code=400, detail="本人配音超过视频时长，请缩短旁白后再生成")
        object_name = f"video-own-voice/jobs/{job_id}.wav"
        storage = get_minio_client()
        await storage.aupload_file(AUDIO_BUCKET, object_name, audio, "audio/wav")
        request["narration_audio"] = {
            "bucket_name": AUDIO_BUCKET,
            "object_name": object_name,
            "duration_seconds": round(seconds, 2),
        }
        request["provider_audio"] = own_voice_uses_model_audio(mode)
        job.request_json = request
        job.updated_at = utc_now_naive()
        await db.flush()
        return request
