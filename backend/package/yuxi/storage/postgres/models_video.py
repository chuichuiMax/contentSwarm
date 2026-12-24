"""视频生产、视频配置与积分账本。"""

from typing import Any

from sqlalchemy import JSON, Boolean, Column, DateTime, Float, Integer, String, Text

from yuxi.storage.postgres.models_business import Base
from yuxi.utils.datetime_utils import format_utc_datetime, utc_now_naive


class VideoModel(Base):
    __tablename__ = "video_models"

    id = Column(String(64), primary_key=True)
    name = Column(String(80), nullable=False)
    provider = Column(String(32), nullable=False, default="wan")
    model_name = Column(String(80), nullable=False)
    workspace_id = Column(String(128), nullable=False, default="")
    api_key = Column(Text, nullable=False, default="")
    region = Column(String(32), nullable=False, default="cn-beijing")
    base_url = Column(String(512), nullable=False, default="")
    point_rates = Column(JSON, nullable=False, default=dict)
    enabled = Column(Boolean, nullable=False, default=True)
    sort_order = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime, default=utc_now_naive)
    updated_at = Column(DateTime, default=utc_now_naive, onupdate=utc_now_naive)

    def to_dict(self, *, include_secret: bool = False) -> dict[str, Any]:
        data = {
            "id": self.id,
            "name": self.name,
            "provider": self.provider,
            "model_name": self.model_name,
            "workspace_id": self.workspace_id or "",
            "region": self.region,
            "base_url": self.base_url or "",
            "point_rates": self.resolved_point_rates,
            "enabled": bool(self.enabled),
            "configured": self.connection_ready,
            "sort_order": self.sort_order,
        }
        if include_secret:
            data["api_key"] = self.api_key or ""
        return data

    @property
    def connection_ready(self) -> bool:
        if not (self.api_key or "").strip():
            return False
        if (self.provider or "wan") == "keenlight":
            return bool((self.base_url or "").strip())
        return bool((self.workspace_id or "").strip())

    @property
    def resolved_point_rates(self) -> dict[str, float]:
        from yuxi.video.pricing import resolve_point_rates

        return resolve_point_rates(
            self.model_name or "", self.point_rates if isinstance(self.point_rates, dict) else {}
        )


class VideoSetting(Base):
    __tablename__ = "video_settings"

    id = Column(String(64), primary_key=True)
    default_prompt = Column(Text, nullable=False, default="")
    subtitle_prompt = Column(Text, nullable=False, default="")
    subtitle_style = Column(String(32), nullable=False, default="white-black")
    subtitle_style_enabled = Column(JSON, nullable=False, default=dict)
    audio_points = Column(Float, nullable=False, default=0)
    cover_points = Column(Float, nullable=False, default=8)
    own_voice_enabled = Column(Boolean, nullable=False, default=True)
    subtitle_switch_enabled = Column(Boolean, nullable=False, default=False)
    token_per_point = Column(Float, nullable=False, default=1458)
    cover_model_name = Column(String(80), nullable=False, default="qwen-image-3.0")
    cover_workspace_id = Column(String(128), nullable=False, default="")
    cover_api_key = Column(Text, nullable=False, default="")
    cover_region = Column(String(32), nullable=False, default="cn-beijing")
    updated_at = Column(DateTime, default=utc_now_naive, onupdate=utc_now_naive)


class VideoTag(Base):
    __tablename__ = "video_tags"

    id = Column(String(64), primary_key=True)
    group_code = Column(String(32), nullable=False, index=True)
    name = Column(String(80), nullable=False)
    prompt_text = Column(Text, nullable=False, default="")
    enabled = Column(Boolean, nullable=False, default=True)
    sort_order = Column(Integer, nullable=False, default=0)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "group_code": self.group_code,
            "name": self.name,
            "prompt_text": self.prompt_text or "",
            "enabled": bool(self.enabled),
            "sort_order": self.sort_order,
        }


class VideoTagCombo(Base):
    __tablename__ = "video_tag_combos"

    id = Column(String(64), primary_key=True)
    name = Column(String(80), nullable=False)
    tag_ids = Column(JSON, nullable=False, default=list)
    enabled = Column(Boolean, nullable=False, default=True)
    sort_order = Column(Integer, nullable=False, default=0)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "tag_ids": list(self.tag_ids or []),
            "enabled": bool(self.enabled),
            "sort_order": self.sort_order,
        }


class VideoOption(Base):
    __tablename__ = "video_options"

    id = Column(String(64), primary_key=True)
    group_code = Column(String(32), nullable=False, index=True)
    value = Column(String(32), nullable=False)
    label = Column(String(80), nullable=False)
    points = Column(Float, nullable=False, default=0)
    enabled = Column(Boolean, nullable=False, default=True)
    is_default = Column(Boolean, nullable=False, default=False)
    sort_order = Column(Integer, nullable=False, default=0)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "group_code": self.group_code,
            "value": self.value,
            "label": self.label,
            "points": self.points,
            "enabled": bool(self.enabled),
            "is_default": bool(self.is_default),
            "sort_order": self.sort_order,
        }


class VideoAudio(Base):
    __tablename__ = "video_audios"

    id = Column(String(64), primary_key=True)
    name = Column(String(120), nullable=False)
    tag_ids = Column(JSON, nullable=False, default=list)
    bucket_name = Column(String(120), nullable=False)
    object_name = Column(Text, nullable=False)
    owner_uid = Column(String(64), nullable=True, index=True)
    enabled = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime, default=utc_now_naive)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "tag_ids": list(self.tag_ids or []),
            "owner_uid": self.owner_uid or "",
            "enabled": bool(self.enabled),
            "created_at": format_utc_datetime(self.created_at),
        }


class VideoUserVoice(Base):
    """用户上传并复刻过的本人声纹。下次口播可直接选用。"""

    __tablename__ = "video_user_voices"

    id = Column(String(64), primary_key=True)
    owner_uid = Column(String(64), nullable=False, index=True)
    name = Column(String(120), nullable=False)
    bucket_name = Column(String(120), nullable=False)
    object_name = Column(Text, nullable=False)
    voice_id = Column(String(160), nullable=False)
    target_model = Column(String(80), nullable=False)
    duration_seconds = Column(Float, nullable=False, default=0)
    created_at = Column(DateTime, default=utc_now_naive)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "duration_seconds": float(self.duration_seconds or 0),
            "created_at": format_utc_datetime(self.created_at),
        }


class TalkingPrompt(Base):
    """口播提示词。有人物和没有人物分开保存，生成时替换占位符。"""

    __tablename__ = "talking_prompts"

    id = Column(String(64), primary_key=True)
    presence = Column(String(32), nullable=False, index=True)
    name = Column(String(80), nullable=False)
    narration_prompt = Column(Text, nullable=False, default="")
    script_prompt = Column(Text, nullable=False, default="")
    video_prompt = Column(Text, nullable=False, default="")
    example_bucket = Column(String(120), nullable=False, default="")
    example_object = Column(Text, nullable=False, default="")
    enabled = Column(Boolean, nullable=False, default=True)
    sort_order = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime, default=utc_now_naive)
    updated_at = Column(DateTime, default=utc_now_naive, onupdate=utc_now_naive)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "presence": self.presence,
            "name": self.name,
            "narration_prompt": self.narration_prompt or "",
            "script_prompt": self.script_prompt or "",
            "video_prompt": self.video_prompt or "",
            "enabled": bool(self.enabled),
            "sort_order": self.sort_order,
            "has_example": bool((self.example_object or "").strip()),
            "created_at": format_utc_datetime(self.created_at),
            "updated_at": format_utc_datetime(self.updated_at),
        }


class VideoPointAccount(Base):
    __tablename__ = "video_point_accounts"

    id = Column(String(64), primary_key=True)
    owner_uid = Column(String(64), nullable=False, unique=True, index=True)
    balance = Column(Float, nullable=False, default=0)
    frozen = Column(Float, nullable=False, default=0)
    updated_at = Column(DateTime, default=utc_now_naive, onupdate=utc_now_naive)


class VideoPointLedger(Base):
    __tablename__ = "video_point_ledgers"

    id = Column(String(64), primary_key=True)
    owner_uid = Column(String(64), nullable=False, index=True)
    source = Column(String(32), nullable=False, index=True)
    task_id = Column(String(64), nullable=True, index=True)
    points = Column(Float, nullable=False)
    status = Column(String(32), nullable=False, index=True)
    summary = Column(String(255), nullable=False, default="")
    detail_json = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime, default=utc_now_naive, index=True)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "owner_uid": self.owner_uid,
            "source": self.source,
            "task_id": self.task_id,
            "points": self.points,
            "status": self.status,
            "summary": self.summary,
            "detail": self.detail_json or {},
            "created_at": format_utc_datetime(self.created_at),
        }


class VideoJob(Base):
    __tablename__ = "video_jobs"

    id = Column(String(64), primary_key=True)
    batch_id = Column(String(64), nullable=False, index=True)
    owner_uid = Column(String(64), nullable=False, index=True)
    status = Column(String(32), nullable=False, default="queued", index=True)
    points = Column(Float, nullable=False, default=0)
    model_id = Column(String(64), nullable=False)
    provider_task_id = Column(String(128), nullable=True)
    request_json = Column(JSON, nullable=False, default=dict)
    result_json = Column(JSON, nullable=False, default=dict)
    error_message = Column(Text, nullable=True)
    progress = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime, default=utc_now_naive, index=True)
    updated_at = Column(DateTime, default=utc_now_naive, onupdate=utc_now_naive)

    def to_dict(self) -> dict[str, Any]:
        request = self.request_json or {}
        return {
            "id": self.id,
            "batch_id": self.batch_id,
            "owner_uid": self.owner_uid,
            "status": self.status,
            "points": self.points,
            "progress": self.progress,
            "model_id": self.model_id,
            "kind": request.get("kind") or "",
            "auto_prepare": bool(request.get("auto_prepare")),
            "prepare_stage": request.get("prepare_stage") or "",
            "prompt": request.get("prompt") or "",
            "narration": request.get("narration") or "",
            "script": request.get("script") or "",
            "requirements": request.get("requirements") or "",
            "use_likeness": bool(request.get("use_likeness")),
            "use_own_voice": bool(request.get("use_own_voice")),
            "portrait": request.get("portrait") or None,
            "case_images": request.get("case_images") or [],
            "spaces": request.get("spaces") or [],
            "subtitle": request.get("subtitle"),
            "tags": request.get("tags") or [],
            "combo_id": request.get("combo_id") or "",
            "combo_name": request.get("combo_name") or "",
            "tag_ids": request.get("tag_ids") or [],
            "options": request.get("options") or {},
            "image_ids": request.get("image_ids") or [],
            "images": request.get("images") or [],
            "audio_id": request.get("audio_id"),
            "audio_mode": request.get("audio_mode"),
            "with_audio": bool(request.get("with_audio")),
            "cover": request.get("cover") or {},
            "result": self.result_json or {},
            "error_message": self.error_message,
            "created_at": format_utc_datetime(self.created_at),
            "updated_at": format_utc_datetime(self.updated_at),
        }
