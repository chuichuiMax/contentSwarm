"""视频配置、报价、任务与积分账本。"""

from __future__ import annotations

import random
import uuid
from typing import Any, Sequence

from fastapi import HTTPException
from sqlalchemy import func, or_, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from yuxi.repositories.material_library_repository import MaterialLibraryRepository
from yuxi.storage.minio.client import get_minio_client
from yuxi.utils import logger
from yuxi.storage.postgres.models_business import Department, User
from yuxi.services.material_watermark import gallery_watermark_covers
from yuxi.storage.postgres.models_content import ContentCoverAsset, ContentCoverJob, ContentMaterialCategory
from yuxi.video.watermark import NO_SOURCE_WATERMARK
from yuxi.services.material_watermark import gallery_watermark_covers
from yuxi.storage.postgres.models_content import ContentCoverAsset, ContentMaterialCategory
from yuxi.video.watermark import NO_SOURCE_WATERMARK
from yuxi.storage.postgres.models_video import (
    VideoAudio,
    VideoJob,
    VideoModel,
    VideoOption,
    VideoPointAccount,
    VideoPointLedger,
    VideoSetting,
    VideoTag,
    VideoTagCombo,
)
from yuxi.utils.datetime_utils import utc_now_naive
from yuxi.video.pricing import POINT_RATES, quote_video_points, resolve_point_rates
from yuxi.video.subtitles import (
    SUBTITLE_STYLE_DEFAULT,
    compose_video_prompt,
    recognize_subtitle_from_images,
    split_subtitle_prompt,
    subtitle_char_count,
    subtitle_segment_limit,
    subtitle_style,
    subtitle_styles,
)
from yuxi.video.wan_client import build_image_media, without_cover_only_reference

COMPANY_OWNER = "company"
SOURCE_VIDEO = "视频生产"
SOURCE_CONTENT = "内容生产"
SOURCE_IMAGE = "生图"
TAG_GROUPS = (
    ("camera", "运镜"),
    ("rhythm", "节奏"),
    ("light", "光影"),
    ("mood", "氛围"),
    ("audio", "音频"),
)
VISUAL_TAG_GROUP_CODES = ("camera", "rhythm", "light", "mood")
OPTION_GROUPS = ("duration", "aspect", "clarity", "count")
MAX_IMAGES = 8
FREE_SECONDS_PER_IMAGE = 3
AUDIO_BUCKET = "content-covers"


def _tag_payload(tag: VideoTag) -> dict[str, Any]:
    return {
        "id": tag.id,
        "group_code": tag.group_code,
        "name": tag.name,
        "prompt_text": tag.prompt_text or "",
    }


def complete_visual_tags(
    enabled_tags: Sequence[VideoTag],
    selected: list[dict[str, Any]],
    *,
    rng: random.Random | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """未选运镜/节奏/光影/氛围时，按组随机补一条，保证可正常生产。"""
    picker = rng or random
    by_group: dict[str, list[VideoTag]] = {}
    for tag in enabled_tags:
        if tag.group_code == "audio":
            continue
        by_group.setdefault(tag.group_code, []).append(tag)
    present = {str(item.get("group_code") or "") for item in selected}
    filled: list[dict[str, Any]] = []
    for code in VISUAL_TAG_GROUP_CODES:
        if code in present:
            continue
        candidates = by_group.get(code) or []
        if not candidates:
            continue
        chosen = _tag_payload(picker.choice(candidates))
        filled.append(chosen)
    return [*selected, *filled], filled


def append_auto_tag_prompts(prompt: str, auto_tags: list[dict[str, Any]]) -> str:
    text_prompt = (prompt or "").strip()
    extras: list[str] = []
    for item in auto_tags:
        sentence = str(item.get("prompt_text") or "").strip()
        if not sentence or sentence in text_prompt:
            continue
        extras.append(sentence)
    if not extras:
        return text_prompt
    if not text_prompt:
        return "\n".join(extras)
    return f"{text_prompt}\n" + "\n".join(extras)


SEED_TAGS = [
    ("camera", "镜头缓慢推近", "镜头缓慢推近主体，保持画面稳定。"),
    ("camera", "平稳横移", "镜头平稳横向移动，展示空间关系。"),
    ("camera", "固定机位", "固定机位拍摄，画面不晃动。"),
    ("rhythm", "舒缓", "节奏舒缓，镜头停留更久。"),
    ("rhythm", "紧凑", "节奏紧凑，转场更利落。"),
    ("light", "自然光", "以自然光为主，明暗过渡柔和。"),
    ("light", "暖光", "暖色灯光，室内更温润。"),
    ("mood", "安静", "整体氛围安静、克制。"),
    ("mood", "生活感", "保留真实生活感，不要棚拍感。"),
]
SEED_TAG_COMBOS = (
    (
        "晨光治愈",
        {
            "camera": ("镜头缓慢推近",),
            "rhythm": ("渐快收尾",),
            "light": ("清晨柔光",),
            "mood": ("温馨居家",),
        },
    ),
    (
        "暖调高级",
        {
            "camera": ("轻微环绕",),
            "rhythm": ("节奏轻快",),
            "light": ("暖色夕照",),
            "mood": ("高级质感",),
        },
    ),
    (
        "电影叙事",
        {
            "camera": ("平稳横移",),
            "rhythm": ("一镜到底", "渐快收尾"),
            "light": ("逆光轮廓",),
            "mood": ("电影感",),
        },
    ),
    (
        "极简艺术",
        {
            "camera": ("俯拍缓慢下降",),
            "rhythm": ("节奏轻快",),
            "light": ("明暗对比",),
            "mood": ("极简克制",),
        },
    ),
    (
        "沉浸纪实",
        {
            "camera": ("手持微晃",),
            "rhythm": ("节奏轻快",),
            "light": ("暖色夕照",),
            "mood": ("电影感",),
        },
    ),
    (
        "动感卡点",
        {
            "camera": ("低角度跟拍",),
            "rhythm": ("快切卡点",),
            "light": ("明暗对比",),
            "mood": ("高级质感",),
        },
    ),
)
OLD_SEED_COMBO_NAMES = {
    "稳镜慢推",
    "空间横移",
    "低机位跟拍",
    "俯拍下降",
    "治愈慢推",
    "温馨日常",
    "烟火跟拍",
    "质感俯拍",
    "安静治愈",
    "温馨居家",
    "高级质感",
    "极简克制",
    "卡点快切",
}


def combo_tag_ids_by_name(tags: Sequence[VideoTag], names: Sequence[str]) -> list[str]:
    by_name = {tag.name: tag.id for tag in tags}
    return [by_name[name] for name in names if name in by_name]


def seed_combo_tag_ids(tags: Sequence[VideoTag], spec: dict[str, tuple[str, ...]]) -> list[str]:
    by_group_name = {(tag.group_code, tag.name): tag.id for tag in tags}
    tag_ids: list[str] = []
    for group_code in VISUAL_TAG_GROUP_CODES:
        names = spec.get(group_code) or ()
        tag_ids.extend(by_group_name[(group_code, name)] for name in names if (group_code, name) in by_group_name)
    return tag_ids


def combo_covers_visual_groups(tags: Sequence[VideoTag], tag_ids: Sequence[str]) -> bool:
    selected = {tag.group_code for tag in tags if tag.id in set(tag_ids)}
    return all(code in selected for code in VISUAL_TAG_GROUP_CODES)


def match_combo_name(combos: Sequence[VideoTagCombo], tag_ids: Sequence[str], stored_name: str = "") -> str:
    if stored_name:
        return stored_name
    selected = {str(item) for item in tag_ids if str(item)}
    if not selected:
        return ""
    for combo in combos:
        if {str(item) for item in (combo.tag_ids or [])} == selected:
            return combo.name
    return ""


_OLD_RECOGNIZE_PROMPT = (
    "根据参考图片写一句视频字幕。只使用常用汉字，不要长句，不要生僻字，不要英文和标点。"
    "字数不超过调用时给出的上限，至少 2 个字。多张参考图合成一句，不要每张图一句。只输出这一句字幕，不要解释。"
)
SUBTITLE_PROMPT_SEED = """【识图字幕】
根据这一张家装案例图写一句视频字幕。先看清空间和风格、最出彩的设计或配色、一个氛围词、一个能直接借鉴的点，再收成一句：优先写空间和风格加上最出彩的一点，字数还有余再带上氛围或借鉴点。只使用常用汉字，不要长句，不要生僻字，不要英文和标点，不要分点。字数不超过调用时给出的上限，至少 2 个字。必须写出这张图独有的内容，不要用换一张图也成立的套话。只输出这一句字幕，不要解释。

【成片字幕】
画面上只出现给定的这一句字幕，必须与给定文字逐字相同，不得改字、漏字、多字、换字或自行另写别的字。从第一秒保持到最后一秒。
所有文字、描边和阴影必须完整落在横向 12%–88%、纵向 18%–82% 以内，放在画面下方居中，不得贴边、贴顶、贴底。"""

DURATION_OPTIONS = (
    ("3", "3秒", 12, 1, False),
    ("5", "5秒", 20, 2, True),
    ("8", "8秒", 28, 3, False),
    ("10", "10秒", 36, 4, False),
    ("12", "12秒", 42, 5, False),
    ("15", "15秒", 48, 6, False),
)
SEED_OPTIONS = [
    *[("duration", *item) for item in DURATION_OPTIONS],
    ("aspect", "9:16", "9:16", 0, 1, True),
    ("aspect", "16:9", "16:9", 0, 2, False),
    ("aspect", "1:1", "1:1", 0, 3, False),
    ("aspect", "3:4", "3:4", 0, 4, False),
    ("aspect", "4:3", "4:3", 0, 5, False),
    ("clarity", "720P", "720P", 12, 1, True),
    ("clarity", "1080P", "1080P", 24, 2, False),
    ("count", "1", "1条", 0, 1, True),
    ("count", "2", "2条", 0, 2, False),
    ("count", "3", "3条", 0, 3, False),
]


def _new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:16]}"


VIDEO_SCHEMA_STATEMENTS = (
    "ALTER TABLE IF EXISTS video_audios ADD COLUMN IF NOT EXISTS owner_uid VARCHAR(64)",
    "ALTER TABLE IF EXISTS video_settings ADD COLUMN IF NOT EXISTS cover_points DOUBLE PRECISION NOT NULL DEFAULT 8",
    "ALTER TABLE IF EXISTS video_settings ADD COLUMN IF NOT EXISTS own_voice_enabled BOOLEAN NOT NULL DEFAULT TRUE",
    "ALTER TABLE IF EXISTS video_settings ADD COLUMN IF NOT EXISTS subtitle_switch_enabled BOOLEAN NOT NULL DEFAULT FALSE",
    "ALTER TABLE IF EXISTS video_settings ADD COLUMN IF NOT EXISTS cover_model_name VARCHAR(80) NOT NULL DEFAULT 'qwen-image-3.0'",
    "ALTER TABLE IF EXISTS video_settings ADD COLUMN IF NOT EXISTS cover_workspace_id VARCHAR(128) NOT NULL DEFAULT ''",
    "ALTER TABLE IF EXISTS video_settings ADD COLUMN IF NOT EXISTS cover_api_key TEXT NOT NULL DEFAULT ''",
    "ALTER TABLE IF EXISTS video_settings ADD COLUMN IF NOT EXISTS cover_region VARCHAR(32) NOT NULL DEFAULT 'cn-beijing'",
    "ALTER TABLE IF EXISTS video_models ADD COLUMN IF NOT EXISTS base_url VARCHAR(512) NOT NULL DEFAULT ''",
    "ALTER TABLE IF EXISTS video_models ADD COLUMN IF NOT EXISTS point_rates JSON NOT NULL DEFAULT '{}'",
    "ALTER TABLE IF EXISTS video_settings ADD COLUMN IF NOT EXISTS subtitle_prompt TEXT NOT NULL DEFAULT ''",
    "ALTER TABLE IF EXISTS video_settings ADD COLUMN IF NOT EXISTS subtitle_style VARCHAR(32) NOT NULL DEFAULT 'white-black'",
    "ALTER TABLE IF EXISTS video_settings ADD COLUMN IF NOT EXISTS subtitle_style_enabled JSON NOT NULL DEFAULT '{}'",
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_video_options_group_value ON video_options (group_code, value)",
    "CREATE TABLE IF NOT EXISTS video_tag_combos ("
    "id VARCHAR(64) PRIMARY KEY, "
    "name VARCHAR(80) NOT NULL, "
    "tag_ids JSON NOT NULL DEFAULT '[]', "
    "enabled BOOLEAN NOT NULL DEFAULT TRUE, "
    "sort_order INTEGER NOT NULL DEFAULT 0)",
)


async def ensure_video_schema(db: AsyncSession) -> None:
    """启动时补齐视频表字段。请求路径不再执行这些 DDL。"""
    for statement in VIDEO_SCHEMA_STATEMENTS:
        await db.execute(text(statement))


async def ensure_video_defaults(db: AsyncSession) -> None:
    await db.execute(text("ALTER TABLE IF EXISTS video_audios ADD COLUMN IF NOT EXISTS owner_uid VARCHAR(64)"))
    await db.execute(
        text(
            "ALTER TABLE IF EXISTS video_settings ADD COLUMN IF NOT EXISTS cover_points DOUBLE PRECISION NOT NULL DEFAULT 8"
        )
    )
    await db.execute(
        text(
            "ALTER TABLE IF EXISTS video_settings "
            "ADD COLUMN IF NOT EXISTS own_voice_enabled BOOLEAN NOT NULL DEFAULT TRUE"
        )
    )
    await db.execute(
        text(
            "ALTER TABLE IF EXISTS video_settings "
            "ADD COLUMN IF NOT EXISTS subtitle_switch_enabled BOOLEAN NOT NULL DEFAULT FALSE"
        )
    )
    await db.execute(
        text(
            "ALTER TABLE IF EXISTS video_settings ADD COLUMN IF NOT EXISTS cover_model_name VARCHAR(80) NOT NULL DEFAULT 'qwen-image-3.0'"
        )
    )
    await db.execute(
        text(
            "ALTER TABLE IF EXISTS video_settings ADD COLUMN IF NOT EXISTS cover_workspace_id VARCHAR(128) NOT NULL DEFAULT ''"
        )
    )
    await db.execute(
        text("ALTER TABLE IF EXISTS video_settings ADD COLUMN IF NOT EXISTS cover_api_key TEXT NOT NULL DEFAULT ''")
    )
    await db.execute(
        text(
            "ALTER TABLE IF EXISTS video_settings ADD COLUMN IF NOT EXISTS cover_region VARCHAR(32) NOT NULL DEFAULT 'cn-beijing'"
        )
    )
    await db.execute(
        text("ALTER TABLE IF EXISTS video_models ADD COLUMN IF NOT EXISTS base_url VARCHAR(512) NOT NULL DEFAULT ''")
    )
    await db.execute(
        text("ALTER TABLE IF EXISTS video_models ADD COLUMN IF NOT EXISTS point_rates JSON NOT NULL DEFAULT '{}'")
    )
    subtitle_column = await db.execute(
        text(
            "SELECT 1 FROM information_schema.columns "
            "WHERE table_name = 'video_settings' AND column_name = 'subtitle_prompt'"
        )
    )
    subtitle_column_ready = subtitle_column.first() is not None
    setting = await db.get(VideoSetting, "default")
    if setting is None:
        db.add(
            VideoSetting(
                id="default",
                default_prompt="使用参考图片，保持同一空间和装修风格，生成一段连贯的实景视频。",
                subtitle_prompt=SUBTITLE_PROMPT_SEED,
                subtitle_style=SUBTITLE_STYLE_DEFAULT,
                subtitle_style_enabled={},
                audio_points=8,
                cover_points=8,
                own_voice_enabled=True,
                subtitle_switch_enabled=False,
                token_per_point=1458,
                cover_model_name="qwen-image-3.0",
                cover_workspace_id="",
                cover_api_key="",
                cover_region="cn-beijing",
            )
        )
    elif not subtitle_column_ready or not str(setting.subtitle_prompt or "").strip():
        setting.subtitle_prompt = SUBTITLE_PROMPT_SEED
    elif setting is not None:
        recognize, render = split_subtitle_prompt(setting.subtitle_prompt or "")
        if recognize.strip() == _OLD_RECOGNIZE_PROMPT:
            new_recognize, _new_render = split_subtitle_prompt(SUBTITLE_PROMPT_SEED)
            setting.subtitle_prompt = f"【识图字幕】\n{new_recognize}\n\n【成片字幕】\n{render.strip()}"
        elif "至少 4 个字" in (setting.subtitle_prompt or ""):
            setting.subtitle_prompt = setting.subtitle_prompt.replace("至少 4 个字", "至少 2 个字")
    existing_model = (await db.execute(select(VideoModel.id).limit(1))).first()
    if existing_model is None:
        db.add(
            VideoModel(
                id="vmodel_wan30",
                name="万相 3.0",
                provider="wan",
                model_name="wan3.0-video",
                workspace_id="",
                api_key="",
                region="cn-beijing",
                base_url="",
                point_rates={},
                enabled=True,
                sort_order=1,
            )
        )
    existing_tag = (await db.execute(select(VideoTag.id).limit(1))).first()
    if existing_tag is None:
        for index, (group, name, prompt) in enumerate(SEED_TAGS, start=1):
            db.add(
                VideoTag(
                    id=_new_id("vtag"),
                    group_code=group,
                    name=name,
                    prompt_text=prompt,
                    enabled=True,
                    sort_order=index,
                )
            )
    existing_option = (await db.execute(select(VideoOption.id).limit(1))).first()
    if existing_option is None:
        for value_group, value, label, points, order, is_default in SEED_OPTIONS:
            db.add(
                VideoOption(
                    id=_new_id("vopt"),
                    group_code=value_group,
                    value=value,
                    label=label,
                    points=points,
                    enabled=True,
                    is_default=is_default,
                    sort_order=order,
                )
            )
    account = await db.get(VideoPointAccount, COMPANY_OWNER)
    if account is None:
        db.add(VideoPointAccount(id=COMPANY_OWNER, owner_uid=COMPANY_OWNER, balance=0, frozen=0))
    await _ensure_duration_options(db)
    await db.flush()


async def _ensure_duration_options(db: AsyncSession) -> None:
    rows = (await db.execute(select(VideoOption).where(VideoOption.group_code == "duration"))).scalars().all()
    grouped: dict[str, list[VideoOption]] = {}
    for row in rows:
        grouped.setdefault(str(row.value), []).append(row)
    for duplicates in grouped.values():
        for extra in duplicates[1:]:
            await db.delete(extra)
    await db.flush()
    kept = {value: items[0] for value, items in grouped.items() if items}
    has_default = any(row.is_default for row in kept.values())
    for value, label, points, order, is_default in DURATION_OPTIONS:
        row = kept.get(value)
        if row is None:
            row = VideoOption(
                id=_new_id("vopt"),
                group_code="duration",
                value=value,
                label=label,
                points=points,
                enabled=True,
                is_default=is_default and not has_default,
                sort_order=order,
            )
            try:
                async with db.begin_nested():
                    db.add(row)
                    await db.flush()
            except IntegrityError:
                row = (
                    (
                        await db.execute(
                            select(VideoOption).where(VideoOption.group_code == "duration", VideoOption.value == value)
                        )
                    )
                    .scalars()
                    .first()
                )
            if is_default and not has_default:
                has_default = True
            if row is not None:
                kept[value] = row
        if row is None:
            continue
        row.label = label
    await db.flush()
    visual_tags = (
        (await db.execute(select(VideoTag).where(VideoTag.group_code.in_(VISUAL_TAG_GROUP_CODES)))).scalars().all()
    )
    await db.execute(
        text(
            "CREATE TABLE IF NOT EXISTS video_tag_combos ("
            "id VARCHAR(64) PRIMARY KEY, "
            "name VARCHAR(80) NOT NULL, "
            "tag_ids JSON NOT NULL DEFAULT '[]', "
            "enabled BOOLEAN NOT NULL DEFAULT TRUE, "
            "sort_order INTEGER NOT NULL DEFAULT 0)"
        )
    )
    await db.flush()
    visual_tags = (
        (await db.execute(select(VideoTag).where(VideoTag.group_code.in_(VISUAL_TAG_GROUP_CODES)))).scalars().all()
    )
    existing_combos = (await db.execute(select(VideoTagCombo))).scalars().all()
    seed_names = {name for name, _spec in SEED_TAG_COMBOS}
    if existing_combos and all(combo.name in OLD_SEED_COMBO_NAMES for combo in existing_combos):
        for combo in existing_combos:
            await db.delete(combo)
        await db.flush()
        existing_combos = []
    if not existing_combos:
        for index, (name, spec) in enumerate(SEED_TAG_COMBOS, start=1):
            tag_ids = seed_combo_tag_ids(visual_tags, spec)
            if not combo_covers_visual_groups(visual_tags, tag_ids):
                continue
            db.add(
                VideoTagCombo(
                    id=_new_id("vcombo"),
                    name=name,
                    tag_ids=tag_ids,
                    enabled=True,
                    sort_order=index,
                )
            )
    elif seed_names.isdisjoint({combo.name for combo in existing_combos}):
        next_order = max((combo.sort_order or 0) for combo in existing_combos) + 1
        for name, spec in SEED_TAG_COMBOS:
            tag_ids = seed_combo_tag_ids(visual_tags, spec)
            if not combo_covers_visual_groups(visual_tags, tag_ids):
                continue
            db.add(
                VideoTagCombo(
                    id=_new_id("vcombo"),
                    name=name,
                    tag_ids=tag_ids,
                    enabled=True,
                    sort_order=next_order,
                )
            )
            next_order += 1
    existing_combos = (await db.execute(select(VideoTagCombo))).scalars().all()
    seed_names = {name for name, _spec in SEED_TAG_COMBOS}
    if existing_combos and all(combo.name in OLD_SEED_COMBO_NAMES for combo in existing_combos):
        for combo in existing_combos:
            await db.delete(combo)
        await db.flush()
        existing_combos = []
    if not existing_combos:
        for index, (name, spec) in enumerate(SEED_TAG_COMBOS, start=1):
            tag_ids = seed_combo_tag_ids(visual_tags, spec)
            if not combo_covers_visual_groups(visual_tags, tag_ids):
                continue
            db.add(
                VideoTagCombo(
                    id=_new_id("vcombo"),
                    name=name,
                    tag_ids=tag_ids,
                    enabled=True,
                    sort_order=index,
                )
            )
    elif seed_names.isdisjoint({combo.name for combo in existing_combos}):
        next_order = max((combo.sort_order or 0) for combo in existing_combos) + 1
        for name, spec in SEED_TAG_COMBOS:
            tag_ids = seed_combo_tag_ids(visual_tags, spec)
            if not combo_covers_visual_groups(visual_tags, tag_ids):
                continue
            db.add(
                VideoTagCombo(
                    id=_new_id("vcombo"),
                    name=name,
                    tag_ids=tag_ids,
                    enabled=True,
                    sort_order=next_order,
                )
            )
            next_order += 1


async def _setting(db: AsyncSession) -> VideoSetting:
    await ensure_video_defaults(db)
    setting = await db.get(VideoSetting, "default")
    if setting is None:
        raise HTTPException(status_code=500, detail="视频配置未初始化")
    return setting


def _enabled(rows: list[Any]) -> list[Any]:
    return [row for row in rows if row.enabled]


def subtitle_style_enabled_map(raw: Any) -> dict[str, bool]:
    data = raw if isinstance(raw, dict) else {}
    return {item["id"]: data.get(item["id"], True) is not False for item in subtitle_styles()}


def subtitle_styles_for_catalog(setting: VideoSetting, *, include_disabled: bool) -> list[dict[str, Any]]:
    enabled = subtitle_style_enabled_map(getattr(setting, "subtitle_style_enabled", None))
    rows = []
    for item in subtitle_styles():
        row = dict(item)
        row["enabled"] = enabled[item["id"]]
        if include_disabled or row["enabled"]:
            rows.append(row)
    return rows


def active_subtitle_style_id(setting: VideoSetting) -> str:
    enabled = subtitle_style_enabled_map(getattr(setting, "subtitle_style_enabled", None))
    current = getattr(setting, "subtitle_style", None) or SUBTITLE_STYLE_DEFAULT
    if enabled.get(current):
        return current
    for item in subtitle_styles():
        if enabled[item["id"]]:
            return item["id"]
    return SUBTITLE_STYLE_DEFAULT


def require_subtitle_switch(setting: VideoSetting, payload: dict[str, Any]) -> None:
    if payload.get("subtitle_enabled") and not bool(getattr(setting, "subtitle_switch_enabled", False)):
        raise HTTPException(status_code=400, detail="视频字幕未开启")


def require_subtitle_style_enabled(setting: VideoSetting, style_id: str) -> None:
    if not subtitle_style_enabled_map(getattr(setting, "subtitle_style_enabled", None)).get(style_id):
        raise HTTPException(status_code=400, detail="字幕样式已停用")


IMAGE2_COVER_HINT = "image2 中转站尚未配置，请先到「封面生成」页填写 Base URL、API Key 和模型"
ARK_COVER_HINT = "火山方舟尚未配置，请先在模型供应商中填写火山方舟 API Key"
COVER_BACKEND_HINT = "请先到「封面生成」页配置 image2 中转站，或配置火山方舟后再给封面模板填写使用模型"


def cover_model_configured(setting: VideoSetting) -> bool:
    return bool(
        str(getattr(setting, "cover_model_name", "") or "").strip()
        and str(getattr(setting, "cover_workspace_id", "") or "").strip()
        and str(getattr(setting, "cover_api_key", "") or "").strip()
    )


def cover_settings_public(setting: VideoSetting) -> dict[str, Any]:
    return {
        "cover_model_name": str(getattr(setting, "cover_model_name", "") or "qwen-image-3.0"),
        "cover_workspace_id": str(getattr(setting, "cover_workspace_id", "") or ""),
        "cover_region": str(getattr(setting, "cover_region", "") or "cn-beijing"),
        "cover_api_key_configured": bool(str(getattr(setting, "cover_api_key", "") or "").strip()),
        "cover_model_configured": cover_model_configured(setting),
    }


async def image2_configured(db: AsyncSession) -> bool:
    from yuxi.content_cover.image2_client import Image2Error
    from yuxi.content_cover.image2_settings import resolve_image2_config

    try:
        await resolve_image2_config(db)
        return True
    except Image2Error:
        return False


async def ark_cover_configured(db: AsyncSession) -> bool:
    from yuxi.content_cover.ark_image_client import ark_image_configured

    return await ark_image_configured(db)


async def cover_backend_ready(db: AsyncSession) -> bool:
    if await image2_configured(db):
        return True
    return await ark_cover_configured(db)


async def ensure_cover_backend_ready(db: AsyncSession) -> None:
    if not await cover_backend_ready(db):
        raise HTTPException(status_code=400, detail=COVER_BACKEND_HINT)


async def ensure_cover_backend_for_model(db: AsyncSession, image_model: str | None) -> None:
    model = str(image_model or "").strip()
    if model:
        if not await ark_cover_configured(db):
            raise HTTPException(status_code=400, detail=ARK_COVER_HINT)
        return
    if not await image2_configured(db):
        raise HTTPException(status_code=400, detail=IMAGE2_COVER_HINT)


async def ensure_image2_for_cover(db: AsyncSession) -> None:
    """兼容旧调用；封面未指定模型时要求 image2，指定模型时要求火山方舟。"""
    await ensure_cover_backend_ready(db)


def cover_error_message(exc: Exception) -> str:
    detail = getattr(exc, "detail", None)
    if isinstance(detail, dict):
        nested = detail.get("error") if isinstance(detail.get("error"), dict) else {}
        code = nested.get("code") or detail.get("code") or ""
        message = nested.get("message") or detail.get("message") or detail.get("detail") or ""
        text = f"{code} {message}".strip()
    elif detail is not None:
        text = str(detail)
    else:
        text = str(exc)
    if "IMAGE2_NOT_CONFIGURED" in text or "image2 中转站尚未配置" in text:
        return IMAGE2_COVER_HINT
    if "ARK_NOT_CONFIGURED" in text or "火山方舟尚未配置" in text:
        return ARK_COVER_HINT
    if "封面模型" in text or "Qwen-Image" in text or "COVER_BACKEND" in text:
        return (text or COVER_BACKEND_HINT)[:500]
    return (text or "封面任务启动失败")[:500]


def normalize_video_cover_prompt(prompt: str) -> str:
    """把视频封面提示词里残留的 3:4 / 1440 画布说法改成 1080×1920 / 9:16。"""
    body = (prompt or "").replace("\r\n", "\n").replace("\r", "\n")
    replacements = (
        ("1080×1440", "1080×1920"),
        ("1080x1440", "1080x1920"),
        ("1080*1440", "1080*1920"),
        ("1080 × 1440", "1080 × 1920"),
        ("1440px画布", "1920px画布"),
        ("1440px 画布", "1920px 画布"),
        ("1440像素", "1920像素"),
        ("1440 像素", "1920 像素"),
        ("3:4", "9:16"),
        ("3：4", "9:16"),
        ("y=720px", "y=960px"),
        ("y=720", "y=960"),
        ("y=625—815px", "y=833—1087px"),
        ("y=625-815px", "y=833-1087px"),
        ("左右安全边距不少于60px", "左右安全边距不少于130px"),
        ("左右安全边距不少于 60px", "左右安全边距不少于 130px"),
        ("总宽不超过960px", "总宽不超过820px"),
        ("总宽不超过 960px", "总宽不超过 820px"),
        ("不删字、不裁切、不换行", "不删字、不裁切；一行放不下时先缩小字号，再换行"),
        ("小红书装修封面", "竖版视频封面"),
        ("参考字号105—130px", "参考字号72—96px"),
        ("参考字号105-130px", "参考字号72-96px"),
        (
            "仅在画面左侧中上部叠加以下封面文字",
            "在画面左侧中上部、文字安全区以内叠加以下封面文字，文字左边缘不要贴画布左边",
        ),
        ("字号大、左对齐", "左对齐"),
        (
            "文字总宽度不超过画面左侧45%",
            "文字整体左对齐，左右都要留在安全区内，左边缘距画布左边不少于 18%，右边缘不超过 82%",
        ),
        (
            "主标题：白色粗体中文，两行，分别为「{标题第一行}」「{标题第二行}」",
            "主标题：白色粗体中文，按封面标题原文绘制；标题有换行时按原换行显示，没有换行时只画一行，不要补空行或空括号",
        ),
        (
            "封面只允许出现两行文字，第一行字内容必须来自本次提供的封面标题。",
            "封面只允许出现主标题和副标题。主标题必须来自本次提供的封面标题。",
        ),
    )
    for old, new in replacements:
        body = body.replace(old, new)
    return _cap_video_cover_font_sizes(body).strip()


def _cap_video_cover_font_sizes(prompt: str) -> str:
    """视频封面提示词里的字号超过 140 时，改成按 140 绘制。"""
    import re

    def _cap(match: re.Match[str]) -> str:
        size = int(match.group(2))
        if size <= 140:
            return match.group(0)
        return f"{match.group(1)}140{match.group(3)}"

    return re.sub(r"((?:字号|字体大小)[^\n]{0,24}?)(\d+)(\s*(?:px|号)?)", _cap, prompt)


def bind_video_cover_copy(prompt: str, *, title: str, subtitle: str) -> str:
    """把视频封面提示词里的示例文案和占位符换成用户填写的标题、副标题。"""
    import re

    body = (prompt or "").replace("\r\n", "\n").replace("\r", "\n")
    title_text = (title or "").strip()
    subtitle_text = (subtitle or "").strip()
    title_lines = [line.strip() for line in title_text.splitlines() if line.strip()]
    first_title_line = title_lines[0] if title_lines else title_text
    second_title_line = title_lines[1] if len(title_lines) > 1 else ""
    for token, value in (
        ("{标题第一行}", first_title_line),
        ("{标题第二行}", second_title_line),
        ("{封面标题}", title_text),
        ("{封面副标题}", subtitle_text),
        ("{line1}", title_text),
        ("{line2}", subtitle_text),
        ("主标题示例", title_text),
        ("副标题示例", subtitle_text),
    ):
        body = body.replace(token, value)
    if not second_title_line:
        body = body.replace("「」", "")

    title_match = re.search(r"第一行主标题大字[:：]\s*(.+)", body)
    subtitle_match = re.search(r"第二行副标题小字[:：]\s*(.+)", body)
    samples = []
    if title_match:
        samples.append((title_match.group(1).strip(), title_text))
    if subtitle_match:
        samples.append((subtitle_match.group(1).strip(), subtitle_text))
    for sample, value in sorted(samples, key=lambda item: len(item[0]), reverse=True):
        if len(sample) >= 2 and sample != value:
            body = body.replace(sample, value)
    body = re.sub(
        r"面积统一写为“[^”]+”[，。]?",
        "面积、数字和单位按封面标题、副标题原文绘制，不得改写。",
        body,
    )
    return body.strip()


def video_cover_text_safe_zone(*, generated_size: str, output_size: str) -> str:
    """按生图画布到成品尺寸的居中裁切，给出文字必须留在的区域。"""

    def _parse(size: str) -> tuple[int, int]:
        width, height = size.lower().replace("*", "x").split("x", 1)
        return int(width), int(height)

    generated_w, generated_h = _parse(generated_size)
    output_w, output_h = _parse(output_size)
    scale = max(output_w / generated_w, output_h / generated_h)
    scaled_w = generated_w * scale
    scaled_h = generated_h * scale
    crop_x = max(0.0, (scaled_w - output_w) / (2 * scaled_w))
    crop_y = max(0.0, (scaled_h - output_h) / (2 * scaled_h))
    # 裁掉的部分之外，成品四边再留约 12% 的可见边距，避免标题贴边。
    final_margin = 0.12
    inset_x = min(0.24, crop_x + final_margin * (output_w / scaled_w))
    inset_y = min(0.22, crop_y + final_margin * (output_h / scaled_h))
    left = max(12, round(inset_x * 100))
    top = max(12, round(inset_y * 100))
    crops = []
    if crop_x >= 0.005:
        crops.append(f"左右各裁掉约 {round(crop_x * 100)}% 宽度")
    if crop_y >= 0.005:
        crops.append(f"上下各裁掉约 {round(crop_y * 100)}% 高度")
    if crops:
        canvas = (
            f"生图画布是 {generated_w}×{generated_h}，保存为 {output_w}×{output_h} 时会居中裁切，"
            + "，".join(crops)
            + "。"
        )
    else:
        canvas = f"封面成品尺寸是 {output_w}×{output_h}。"
    return (
        "【文字安全区】\n"
        f"{canvas}\n"
        f"所有文字、描边和阴影必须完整落在横向 {left}%–{100 - left}%、纵向 {top}%–{100 - top}% 以内。\n"
        "标题、副标题与四边至少保持明显空隙；即使上文要求靠左、靠上、靠右或靠近边缘，"
        "也不得进入安全区之外，不得贴边、贴顶、贴底，不得被裁切。"
        "一行放不下时先缩小字号，再换行，不得把字拉到画布边缘。"
    )


def _cover_text_units(text: str) -> float:
    units = 0.0
    for char in text:
        if char.isspace():
            continue
        units += 0.55 if ord(char) < 128 else 1.0
    return units


VIDEO_COVER_MIN_FONT = 40
VIDEO_COVER_MAX_TITLE_FONT = 140
VIDEO_COVER_MAX_SUBTITLE_FONT = 48


def video_cover_font_sizes(
    *,
    title: str,
    subtitle: str,
    canvas_width: int = 1080,
    inset_ratio: float = 0.12,
) -> tuple[int, int]:
    """按最长一行和安全区宽度算出字号。不先压到 40，算出多少就用多少。"""
    title_lines = [line.strip() for line in (title or "").splitlines() if line.strip()]
    subtitle_text = (subtitle or "").strip()
    title_units = max((_cover_text_units(line) for line in title_lines), default=0.0)
    subtitle_units = _cover_text_units(subtitle_text)
    usable = max(1.0, canvas_width * (1 - 2 * inset_ratio))
    title_px = (
        VIDEO_COVER_MAX_TITLE_FONT if title_units <= 0 else min(VIDEO_COVER_MAX_TITLE_FONT, int(usable / title_units))
    )
    subtitle_cap = min(VIDEO_COVER_MAX_SUBTITLE_FONT, max(VIDEO_COVER_MIN_FONT, title_px - 8))
    subtitle_px = subtitle_cap if subtitle_units <= 0 else min(subtitle_cap, int(usable / subtitle_units))
    return title_px, subtitle_px


def require_video_cover_font_fits(*, title: str, subtitle: str) -> tuple[int, int]:
    title_px, subtitle_px = video_cover_font_sizes(title=title, subtitle=subtitle)
    if title_px < VIDEO_COVER_MIN_FONT or subtitle_px < VIDEO_COVER_MIN_FONT:
        raise HTTPException(status_code=400, detail="封面文字按比例缩小后仍小于 40 号，无法生成")
    return title_px, subtitle_px


def video_cover_font_limits(
    *,
    title: str,
    subtitle: str,
    canvas_width: int = 1080,
    inset_ratio: float = 0.12,
    title_px: int | None = None,
    subtitle_px: int | None = None,
) -> str:
    """按最长一行估算字号。字多时按比例缩小，算出的字号不低于 40 就按该字号绘制。"""
    title_lines = [line.strip() for line in (title or "").splitlines() if line.strip()]
    subtitle_text = (subtitle or "").strip()
    title_units = max((_cover_text_units(line) for line in title_lines), default=0.0)
    subtitle_units = _cover_text_units(subtitle_text)
    planned_title, planned_subtitle = video_cover_font_sizes(
        title=title,
        subtitle=subtitle,
        canvas_width=canvas_width,
        inset_ratio=inset_ratio,
    )
    title_px = planned_title if title_px is None else int(title_px)
    subtitle_px = planned_subtitle if subtitle_px is None else int(subtitle_px)
    return (
        "【字号】\n"
        "封面文字按最大 140 号绘制；若上文或模板要求更大字号，仍按 140 号生成，不要因此放弃出图。\n"
        f"主标题单行按 {title_units:.1f} 个汉字宽计算，字号按 {title_px}px 绘制，最大不超过 140px；"
        f"副标题按 {subtitle_units:.1f} 个汉字宽计算，字号按 {subtitle_px}px 绘制。\n"
        "文字超出安全区时，按超出比例缩小字号，不要直接缩到 40 号。"
        "按比例算出的字号大于或等于 40 号时，按该字号绘制并显示。"
        "文字本身放得进安全区、只是位置偏出时，保持字号，把整行移到安全区内侧。"
        "上文若要求字号大、固定参考字号或把文字铺满一侧，与本段冲突时以本段字号为准。"
        "排版从安全区内侧起排，不得再把文字挪到贴边位置。"
    )


def lock_video_cover_copy(style_prompt: str, *, title: str, subtitle: str) -> str:
    """视频封面提示词保留字体和排版，文案改成用户填写的标题和副标题。"""
    title_text = (title or "").strip()
    subtitle_text = (subtitle or "").strip()
    body = bind_video_cover_copy(style_prompt, title=title_text, subtitle=subtitle_text)
    sections = [body] if body else []
    sections.append(
        "封面成品上唯一允许出现的文字如下，必须逐字绘制，不得改写、遗漏、调换或另写其他句子；标题可按换行显示。\n"
        f"封面主标题：\n{title_text}\n"
        f"封面副标题：\n{subtitle_text}"
    )
    return "\n\n".join(section for section in sections if section).strip()


def replace_video_cover_font_limits(
    prompt: str,
    *,
    title: str,
    subtitle: str,
    title_px: int,
    subtitle_px: int,
) -> str:
    head = (prompt or "").split("【字号】", 1)[0].rstrip()
    limits = video_cover_font_limits(title=title, subtitle=subtitle, title_px=title_px, subtitle_px=subtitle_px)
    return f"{head}\n\n{limits}".strip()


def build_qwen_cover_prompt(
    *,
    prompt_body: str,
    title: str,
    subtitle: str,
    title_px: int | None = None,
    subtitle_px: int | None = None,
) -> str:
    locked = lock_video_cover_copy(normalize_video_cover_prompt(prompt_body), title=title, subtitle=subtitle)
    safe_zone = video_cover_text_safe_zone(generated_size="1080x1920", output_size="1080x1920")
    font_limits = video_cover_font_limits(title=title, subtitle=subtitle, title_px=title_px, subtitle_px=subtitle_px)
    return (
        "请基于参考底图生成竖版视频封面。\n\n"
        f"{locked}\n\n"
        "不要在画面任何位置新增 Logo、品牌水印、角标或模糊字迹；"
        "若底图右下角本来没有水印，成品也必须保持干净，不得出现 Qwen、模型名或其他半透明文字。\n\n"
        f"{safe_zone}\n"
        f"{font_limits}"
    ).strip()


async def get_catalog(db: AsyncSession, *, include_disabled: bool = False) -> dict[str, Any]:
    setting = await _setting(db)
    models = (await db.execute(select(VideoModel).order_by(VideoModel.sort_order))).scalars().all()
    tags = (await db.execute(select(VideoTag).order_by(VideoTag.sort_order))).scalars().all()
    options = (await db.execute(select(VideoOption).order_by(VideoOption.sort_order))).scalars().all()
    audios = (await db.execute(select(VideoAudio).order_by(VideoAudio.created_at.desc()))).scalars().all()
    combos = (await db.execute(select(VideoTagCombo).order_by(VideoTagCombo.sort_order))).scalars().all()
    if not include_disabled:
        models = _enabled(list(models))
        tags = _enabled(list(tags))
        options = _enabled(list(options))
        audios = _enabled(list(audios))
        combos = _enabled(list(combos))
    grouped_tags = {code: {"code": code, "name": name, "tags": []} for code, name in TAG_GROUPS}
    for tag in tags:
        grouped_tags.setdefault(tag.group_code, {"code": tag.group_code, "name": tag.group_code, "tags": []})
        grouped_tags[tag.group_code]["tags"].append(tag.to_dict())
    grouped_options: dict[str, list] = {code: [] for code in OPTION_GROUPS}
    for option in options:
        grouped_options.setdefault(option.group_code, []).append(option.to_dict())
    image2_ready = await image2_configured(db)
    cover_ready = image2_ready or await ark_cover_configured(db)
    return {
        "default_prompt": setting.default_prompt,
        "subtitle_prompt": setting.subtitle_prompt or "",
        "subtitle_style": active_subtitle_style_id(setting),
        "subtitle_styles": subtitle_styles_for_catalog(setting, include_disabled=include_disabled),
        "audio_points": setting.audio_points,
        "cover_points": float(getattr(setting, "cover_points", 8) or 0),
        "own_voice_enabled": bool(getattr(setting, "own_voice_enabled", True)),
        "subtitle_switch_enabled": bool(getattr(setting, "subtitle_switch_enabled", False)),
        "token_per_point": setting.token_per_point,
        **cover_settings_public(setting),
        "image2_configured": image2_ready,
        "cover_backend_ready": cover_ready,
        "point_rate_presets": {name: dict(rates) for name, rates in POINT_RATES.items()},
        "models": [item.to_dict(include_secret=include_disabled) for item in models],
        "tag_groups": list(grouped_tags.values()),
        "tag_combos": [item.to_dict() for item in combos],
        "options": grouped_options,
        "max_images": _max_images(options, models),
        "talking_max_cases": _talking_max_cases(options, models),
        "audios": await _audio_dicts(db, audios),
    }


def _enabled_duration_seconds(options: Sequence[VideoOption]) -> list[int]:
    seconds = []
    for option in options:
        if option.group_code != "duration" or not option.enabled:
            continue
        try:
            seconds.append(int(str(option.value)))
        except (TypeError, ValueError):
            continue
    return seconds


def _enabled_model_name(models: Sequence[VideoModel]) -> str:
    enabled = [item for item in models if item.enabled]
    return str(enabled[0].model_name) if enabled else ""


def max_images_for_durations(seconds: list[int], *, model_name: str = "") -> int:
    """自由创作按最长时长每张 3 秒计算可选参考图，且不超过模型一次能收的参考图。"""
    from yuxi.video.talking import model_reference_image_max

    longest = max((int(item) for item in seconds), default=0)
    limit = max(1, longest // FREE_SECONDS_PER_IMAGE) if longest else MAX_IMAGES
    if model_name:
        limit = min(limit, model_reference_image_max(model_name))
    return limit


def _max_images(options: Sequence[VideoOption], models: Sequence[VideoModel]) -> int:
    return max_images_for_durations(_enabled_duration_seconds(options), model_name=_enabled_model_name(models))


def _talking_max_cases(options: Sequence[VideoOption], models: Sequence[VideoModel]) -> int:
    from yuxi.video.talking import talking_max_cases_for_durations

    return talking_max_cases_for_durations(_enabled_duration_seconds(options), model_name=_enabled_model_name(models))


async def video_image_limit(db: AsyncSession) -> int:
    await ensure_video_defaults(db)
    options = (await db.execute(select(VideoOption).where(VideoOption.group_code == "duration"))).scalars().all()
    model = (
        (
            await db.execute(
                select(VideoModel).where(VideoModel.enabled.is_(True)).order_by(VideoModel.sort_order).limit(1)
            )
        )
        .scalars()
        .first()
    )
    return max_images_for_durations(
        _enabled_duration_seconds(list(options)),
        model_name=str(getattr(model, "model_name", "") or ""),
    )


async def update_settings(db: AsyncSession, payload: dict[str, Any]) -> dict[str, Any]:
    setting = await _setting(db)
    if "default_prompt" in payload:
        setting.default_prompt = str(payload["default_prompt"] or "")
    if "subtitle_prompt" in payload:
        setting.subtitle_prompt = str(payload["subtitle_prompt"] or "")
    if "subtitle_style_enabled" in payload:
        incoming = payload.get("subtitle_style_enabled")
        if not isinstance(incoming, dict):
            raise HTTPException(status_code=400, detail="字幕样式启用状态无效")
        enabled = subtitle_style_enabled_map(incoming)
        if not any(enabled.values()):
            raise HTTPException(status_code=400, detail="至少保留一套启用的字幕样式")
        setting.subtitle_style_enabled = enabled
    if "subtitle_style" in payload:
        try:
            setting.subtitle_style = subtitle_style(str(payload.get("subtitle_style") or ""))["id"]
        except ValueError:
            raise HTTPException(status_code=400, detail="字幕样式不存在") from None
    if "subtitle_style" in payload or "subtitle_style_enabled" in payload:
        require_subtitle_style_enabled(setting, setting.subtitle_style or SUBTITLE_STYLE_DEFAULT)
    if "audio_points" in payload:
        setting.audio_points = float(payload["audio_points"])
    if "cover_points" in payload:
        setting.cover_points = float(payload["cover_points"])
    if "own_voice_enabled" in payload:
        setting.own_voice_enabled = bool(payload["own_voice_enabled"])
    if "subtitle_switch_enabled" in payload:
        setting.subtitle_switch_enabled = bool(payload["subtitle_switch_enabled"])
    if "token_per_point" in payload:
        setting.token_per_point = float(payload["token_per_point"])
    if "cover_model_name" in payload:
        setting.cover_model_name = str(payload.get("cover_model_name") or "qwen-image-3.0").strip() or "qwen-image-3.0"
    if "cover_workspace_id" in payload:
        setting.cover_workspace_id = str(payload.get("cover_workspace_id") or "").strip()
    if "cover_region" in payload:
        setting.cover_region = str(payload.get("cover_region") or "cn-beijing").strip() or "cn-beijing"
    if "cover_api_key" in payload and str(payload.get("cover_api_key") or "").strip():
        setting.cover_api_key = str(payload["cover_api_key"]).strip()
    setting.updated_at = utc_now_naive()
    await db.flush()
    return await get_catalog(db, include_disabled=True)


async def save_model(db: AsyncSession, payload: dict[str, Any], model_id: str | None = None) -> dict[str, Any]:
    await ensure_video_defaults(db)
    row = await db.get(VideoModel, model_id) if model_id else None
    if row is None:
        row = VideoModel(id=model_id or _new_id("vmodel"), provider="wan", region="cn-beijing")
        db.add(row)
    provider = str(payload.get("provider") or row.provider or "wan").strip() or "wan"
    if provider not in {"wan", "keenlight"}:
        raise HTTPException(status_code=400, detail="视频接入方式只支持阿里云万相或 KeenLight 网关")
    row.provider = provider
    row.name = str(payload.get("name") or row.name or "万相")
    row.model_name = str(payload.get("model_name") or row.model_name or "wan3.0-video")
    row.workspace_id = str(payload.get("workspace_id") if "workspace_id" in payload else row.workspace_id or "")
    if payload.get("api_key"):
        row.api_key = str(payload["api_key"]).strip()
    row.region = str(payload.get("region") or row.region or "cn-beijing")
    row.base_url = (
        str(payload.get("base_url") if "base_url" in payload else getattr(row, "base_url", "") or "")
        .strip()
        .rstrip("/")
    )
    if isinstance(payload.get("point_rates"), dict):
        stored = {}
        for level in ("480P", "720P", "1080P"):
            value = payload["point_rates"].get(level)
            if value not in (None, ""):
                stored[level] = float(value)
        row.point_rates = stored or resolve_point_rates(row.model_name, None)
    row.enabled = bool(payload.get("enabled", True))
    row.updated_at = utc_now_naive()
    await db.flush()
    return row.to_dict()


async def save_tag(db: AsyncSession, payload: dict[str, Any], tag_id: str | None = None) -> dict[str, Any]:
    await ensure_video_defaults(db)
    row = await db.get(VideoTag, tag_id) if tag_id else None
    if row is None:
        row = VideoTag(id=tag_id or _new_id("vtag"))
        db.add(row)
    row.group_code = str(payload.get("group_code") or row.group_code or "camera")
    row.name = str(payload.get("name") or row.name or "")
    row.prompt_text = str(payload.get("prompt_text") if "prompt_text" in payload else row.prompt_text or "")
    row.enabled = bool(payload.get("enabled", True))
    row.sort_order = int(payload.get("sort_order") or row.sort_order or 0)
    await db.flush()
    return row.to_dict()


async def save_tag_combo(db: AsyncSession, payload: dict[str, Any], combo_id: str | None = None) -> dict[str, Any]:
    await ensure_video_defaults(db)
    name = str(payload.get("name") or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="请填写组合名")
    raw_ids = payload.get("tag_ids") if isinstance(payload.get("tag_ids"), list) else []
    tag_ids = [str(item).strip() for item in raw_ids if str(item).strip()]
    if not tag_ids:
        raise HTTPException(status_code=400, detail="请选择运镜、节奏、光影和氛围标签")
    visual_tags = (
        (await db.execute(select(VideoTag).where(VideoTag.group_code.in_(VISUAL_TAG_GROUP_CODES)))).scalars().all()
    )
    visual_ids = {tag.id for tag in visual_tags}
    if any(tag_id not in visual_ids for tag_id in tag_ids):
        raise HTTPException(status_code=400, detail="组合只能包含运镜、节奏、光影和氛围标签")
    if not combo_covers_visual_groups(visual_tags, tag_ids):
        raise HTTPException(status_code=400, detail="组合需要同时包含运镜、节奏、光影和氛围")
    row = await db.get(VideoTagCombo, combo_id) if combo_id else None
    if row is None:
        row = VideoTagCombo(id=combo_id or _new_id("vcombo"))
        db.add(row)
    row.name = name
    row.tag_ids = tag_ids
    row.enabled = bool(payload.get("enabled", True))
    row.sort_order = int(payload.get("sort_order") or row.sort_order or 0)
    await db.flush()
    return row.to_dict()


async def delete_tag_combo(db: AsyncSession, combo_id: str) -> None:
    row = await db.get(VideoTagCombo, combo_id)
    if row is None:
        raise HTTPException(status_code=404, detail="标签组合不存在")
    await db.delete(row)
    await db.flush()


async def save_option(db: AsyncSession, payload: dict[str, Any], option_id: str | None = None) -> dict[str, Any]:
    await ensure_video_defaults(db)
    row = await db.get(VideoOption, option_id) if option_id else None
    if row is None:
        row = VideoOption(id=option_id or _new_id("vopt"))
        db.add(row)
    row.group_code = str(payload.get("group_code") or row.group_code)
    row.value = str(payload.get("value") or row.value or "")
    row.label = str(payload.get("label") or row.label or row.value)
    row.points = float(payload.get("points") if payload.get("points") is not None else row.points or 0)
    row.enabled = bool(payload.get("enabled", True))
    row.is_default = bool(payload.get("is_default", False))
    if payload.get("sort_order") is not None:
        row.sort_order = int(payload.get("sort_order"))
    elif row.sort_order is None:
        row.sort_order = 0
    await db.flush()
    return row.to_dict()


async def _audio_dicts(db: AsyncSession, rows: list[VideoAudio]) -> list[dict]:
    uids = {row.owner_uid for row in rows if row.owner_uid}
    names: dict[str, str] = {}
    if uids:
        found = (await db.execute(select(User.uid, User.username).where(User.uid.in_(uids)))).all()
        names = {uid: username or "" for uid, username in found}
    items = []
    for row in rows:
        item = row.to_dict()
        item["uploader_name"] = names.get(row.owner_uid or "") or ""
        try:
            item["preview_url"] = browser_playback_url(row.bucket_name, row.object_name)
        except Exception:
            logger.warning("audio preview url failed: %s", row.id)
            item["preview_url"] = ""
        items.append(item)
    return items


async def resolve_audio_tag_ids(db: AsyncSession, names: list[str]) -> list[str]:
    await ensure_video_defaults(db)
    tags = (await db.execute(select(VideoTag).where(VideoTag.group_code == "audio"))).scalars().all()
    by_name = {tag.name: tag for tag in tags}
    order = max((tag.sort_order for tag in tags), default=0)
    ids: list[str] = []
    seen: set[str] = set()
    for raw in names:
        name = str(raw or "").strip()
        if not name or name in seen:
            continue
        seen.add(name)
        tag = by_name.get(name)
        if tag is None:
            order += 1
            tag = VideoTag(
                id=_new_id("vtag"),
                group_code="audio",
                name=name,
                prompt_text="",
                enabled=True,
                sort_order=order,
            )
            db.add(tag)
            await db.flush()
            by_name[name] = tag
        if tag.id not in ids:
            ids.append(tag.id)
    return ids


async def create_audio(
    db: AsyncSession,
    *,
    name: str,
    tag_ids: list[str],
    data: bytes,
    filename: str,
    owner_uid: str,
    tag_names: list[str] | None = None,
) -> dict:
    await ensure_video_defaults(db)
    object_name = f"video-audio/{uuid.uuid4().hex}_{filename}"
    client = get_minio_client()
    await client.aupload_file(AUDIO_BUCKET, object_name, data, "audio/mpeg")
    resolved_tags = list(tag_ids)
    if tag_names:
        resolved_tags = await resolve_audio_tag_ids(db, tag_names)
    row = VideoAudio(
        id=_new_id("vaudio"),
        name=name or filename,
        tag_ids=resolved_tags,
        bucket_name=AUDIO_BUCKET,
        object_name=object_name,
        owner_uid=owner_uid,
        enabled=True,
    )
    db.add(row)
    await db.flush()
    return row.to_dict()


async def update_audio(db: AsyncSession, audio_id: str, payload: dict[str, Any]) -> dict:
    row = await db.get(VideoAudio, audio_id)
    if row is None:
        raise HTTPException(status_code=404, detail="音频不存在")
    if payload.get("name"):
        row.name = str(payload["name"]).strip() or row.name
    if "enabled" in payload and payload["enabled"] is not None:
        row.enabled = bool(payload["enabled"])
    if payload.get("tag_names") is not None:
        row.tag_ids = await resolve_audio_tag_ids(db, list(payload.get("tag_names") or []))
    elif payload.get("tag_ids") is not None:
        row.tag_ids = [str(item) for item in payload.get("tag_ids") or []]
    await db.flush()
    return row.to_dict()


async def get_points_summary(db: AsyncSession, owner_uid: str) -> dict[str, Any]:
    company = await _account(db, COMPANY_OWNER)
    personal = await db.get(VideoPointAccount, owner_uid)
    setting = await _setting(db)
    consumed = await db.scalar(
        select(func.coalesce(func.sum(VideoPointLedger.points), 0)).where(
            VideoPointLedger.status == "settled",
            VideoPointLedger.points > 0,
            VideoPointLedger.source.in_([SOURCE_VIDEO, SOURCE_CONTENT, SOURCE_IMAGE]),
        )
    )
    return {
        "company_balance": company.balance,
        "company_frozen": company.frozen,
        "personal_balance": None if personal is None else personal.balance,
        "personal_frozen": 0 if personal is None else personal.frozen,
        "personal_limited": personal is not None,
        "token_per_point": setting.token_per_point,
        "consumed_points": float(consumed or 0),
        "estimated_tokens": round(float(consumed or 0) * float(setting.token_per_point), 2),
    }


async def _account(db: AsyncSession, owner_uid: str, *, create: bool = True) -> VideoPointAccount:
    row = await db.get(VideoPointAccount, owner_uid)
    if row is None and create:
        row = VideoPointAccount(id=owner_uid, owner_uid=owner_uid, balance=0, frozen=0)
        db.add(row)
        await db.flush()
    if row is None:
        raise HTTPException(status_code=404, detail="积分账户不存在")
    return row


async def adjust_points(db: AsyncSession, *, owner_uid: str, amount: float, summary: str, actor_uid: str) -> dict:
    account = await _account(db, owner_uid)
    account.balance = round(float(account.balance) + float(amount), 2)
    account.updated_at = utc_now_naive()
    ledger = VideoPointLedger(
        id=_new_id("vled"),
        owner_uid=owner_uid,
        source="调整",
        task_id=None,
        points=amount,
        status="settled",
        summary=summary or "管理员调整积分",
        detail_json={"actor_uid": actor_uid},
    )
    db.add(ledger)
    await db.flush()
    return {"balance": account.balance, "ledger": ledger.to_dict()}


async def list_ledger(db: AsyncSession, *, owner_uid: str | None = None, limit: int = 50) -> list[dict]:
    await ensure_video_defaults(db)
    query = select(VideoPointLedger).order_by(VideoPointLedger.created_at.desc()).limit(limit)
    if owner_uid:
        query = query.where(VideoPointLedger.owner_uid == owner_uid)
    rows = (await db.execute(query)).scalars().all()
    return [row.to_dict() for row in rows]


def _pick_option(options: list[VideoOption], group: str, value: str | None) -> VideoOption:
    group_rows = [row for row in options if row.group_code == group and row.enabled]
    if not group_rows:
        raise HTTPException(status_code=400, detail=f"没有可用的{group}选项")
    if value:
        matched = next((row for row in group_rows if row.value == str(value)), None)
        if matched is None:
            raise HTTPException(status_code=400, detail=f"{group} 选项未启用或不存在")
        return matched
    default = next((row for row in group_rows if row.is_default), group_rows[0])
    return default


async def quote_request(db: AsyncSession, payload: dict[str, Any]) -> dict[str, Any]:
    setting = await db.get(VideoSetting, "default")
    if setting is None:
        raise HTTPException(status_code=500, detail="视频配置未初始化")
    options = (
        (await db.execute(select(VideoOption).where(VideoOption.group_code.in_(("duration", "clarity", "aspect")))))
        .scalars()
        .all()
    )
    duration = _pick_option(list(options), "duration", payload.get("duration"))
    clarity = _pick_option(list(options), "clarity", payload.get("clarity"))
    _pick_option(list(options), "aspect", payload.get("aspect"))
    try:
        seconds = int(str(duration.value))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="时长选项必须是秒数") from exc
    model_id = str(payload.get("model_id") or "")
    if model_id:
        model = await db.get(VideoModel, model_id)
        if model is None or not model.enabled:
            model = None
    else:
        model = (
            (
                await db.execute(
                    select(VideoModel).where(VideoModel.enabled.is_(True)).order_by(VideoModel.sort_order).limit(1)
                )
            )
            .scalars()
            .first()
        )
    if model is None:
        raise HTTPException(status_code=400, detail="请选择已启用的视频模型")
    rates = model.resolved_point_rates
    rate = rates.get(str(clarity.value))
    if rate is None:
        raise HTTPException(status_code=400, detail=f"{clarity.value} 没有每秒积分")
    count = 1
    with_audio = bool(payload.get("with_audio"))
    with_cover = payload.get("with_cover", True)
    with_cover = True if with_cover is None else bool(with_cover)
    cover_rate = float(getattr(setting, "cover_points", 8) or 0)
    cover_points = cover_rate if with_cover else 0
    points = quote_video_points(
        seconds=seconds,
        rate_per_second=rate,
        count=count,
        audio_points=setting.audio_points,
        with_audio=with_audio,
        cover_points=cover_rate,
        with_cover=with_cover,
    )
    extras = (setting.audio_points if with_audio else 0) + cover_points
    return {
        "points": points,
        "count": count,
        "unit_points": round((points - extras) / count, 2),
        "audio_points": setting.audio_points if with_audio else 0,
        "cover_points": cover_points,
    }


def job_wants_cover(job: dict) -> bool:
    cover = job.get("cover") or {}
    if cover.get("enabled") is False:
        return False
    return bool(str(cover.get("title") or "").strip() and str(cover.get("subtitle") or "").strip())


def _subtitle_source_images(images: list[dict], cover_image_id: str) -> list[dict]:
    # 封面图同样是参考画面，识图和贴字幕都按已选图片逐张对应。
    _ = cover_image_id
    return list(images)


async def _load_video_images(
    db: AsyncSession, *, owner_uid: str, image_ids: list[str], roles: dict[str, str]
) -> list[dict]:
    repo = MaterialLibraryRepository(db, include_shared=True)
    images = []
    for image_id in image_ids:
        role = str(roles.get(image_id) or "reference")
        item = await repo.get_item_for_user(image_id, owner_uid)
        if item is None or item.material_type != "image":
            raise HTTPException(status_code=400, detail="参考图片不存在或不可用")
        asset = await db.get(ContentCoverAsset, item.asset_id)
        if asset is None:
            raise HTTPException(status_code=400, detail="参考图片文件不存在")
        category_owner = item.category_owner_uid or item.owner_uid
        category = (
            await db.execute(
                select(ContentMaterialCategory).where(
                    ContentMaterialCategory.owner_uid == category_owner,
                    ContentMaterialCategory.material_type == "image",
                    ContentMaterialCategory.id == item.category,
                    ContentMaterialCategory.deleted_at.is_(None),
                )
            )
        ).scalar_one_or_none()
        images.append(
            {
                "id": item.id,
                "asset_id": asset.id,
                "role": role if role in {"reference", "first", "last"} else "reference",
                "bucket_name": asset.bucket_name,
                "object_name": asset.object_name,
                "sha256": asset.sha256,
                "watermark": gallery_watermark_covers(
                    category_id=item.category,
                    owner_uid=category_owner,
                    parent_id=None if category is None else category.parent_id,
                ),
            }
        )
    return images


async def recognize_video_subtitle(db: AsyncSession, *, owner_uid: str, payload: dict[str, Any]) -> dict[str, Any]:
    image_ids = [str(item) for item in (payload.get("image_ids") or []) if str(item).strip()]
    if not image_ids:
        raise HTTPException(status_code=400, detail="请先选择参考图")
    options = (await db.execute(select(VideoOption))).scalars().all()
    duration = _pick_option(list(options), "duration", payload.get("duration"))
    try:
        seconds = int(str(duration.value))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="时长选项必须是秒数") from exc
    cover_image_id = str(payload.get("cover_image_id") or "").strip()
    images = await _load_video_images(
        db,
        owner_uid=owner_uid,
        image_ids=image_ids,
        roles=payload.get("image_roles") or {},
    )
    sources = _subtitle_source_images(images, cover_image_id)
    if len(sources) < 2:
        raise HTTPException(status_code=400, detail="从图片识别字幕至少需要两张参考图")
    setting = await _setting(db)
    instruction, _render = split_subtitle_prompt(setting.subtitle_prompt or "")
    storage = get_minio_client()
    blobs = []
    for image in sources:
        blobs.append(await storage.adownload_file(image["bucket_name"], image["object_name"]))
    limit = subtitle_segment_limit(seconds, len(sources))
    try:
        lines = [
            await recognize_subtitle_from_images([blob], instruction=instruction, limit=limit, per_image=True)
            for blob in blobs
        ]
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"text": " / ".join(lines), "lines": lines, "limit": limit}


def _subtitle_request(setting: VideoSetting, enabled: bool | None, lines: list[str]) -> dict[str, Any] | None:
    if enabled is None:
        return None
    if not enabled:
        return {"enabled": False, "text": "", "lines": []}
    try:
        style_id = active_subtitle_style_id(setting)
        require_subtitle_style_enabled(setting, style_id)
        style = subtitle_style(style_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="字幕样式不存在") from exc
    return {"enabled": True, "text": " / ".join(lines), "lines": lines, "style": style}


def _job_subtitle(payload: dict[str, Any], *, seconds: int, image_count: int = 1) -> tuple[bool | None, list[str]]:
    if "subtitle_enabled" not in payload or payload.get("subtitle_enabled") is None:
        return None, []
    enabled = bool(payload.get("subtitle_enabled"))
    if not enabled:
        return False, []
    raw_lines = payload.get("subtitle_lines")
    if isinstance(raw_lines, list) and raw_lines:
        lines = [str(item or "").strip() for item in raw_lines]
    else:
        text = str(payload.get("subtitle_text") or "").strip()
        lines = [text] if text else []
    if not lines or any(not item for item in lines):
        raise HTTPException(status_code=400, detail="请先从图片识别字幕，或为每张参考图填写字幕")
    if len(lines) != max(1, image_count):
        raise HTTPException(status_code=400, detail=f"需要为 {image_count} 张参考图各写一句字幕")
    limit = subtitle_segment_limit(seconds, image_count)
    for line in lines:
        count = subtitle_char_count(line)
        if count < 2:
            raise HTTPException(status_code=400, detail="每句字幕至少 2 个字")
        if count > limit:
            raise HTTPException(status_code=400, detail=f"每句字幕不能超过 {limit} 个字")
    return True, lines


async def create_jobs(db: AsyncSession, *, owner_uid: str, payload: dict[str, Any]) -> list[dict]:
    from yuxi.services.ai_cover_template_service import cover_template_image_model, pick_random_video_cover_prompt

    with_cover = payload.get("with_cover", True)
    with_cover = True if with_cover is None else bool(with_cover)
    await ensure_video_defaults(db)
    catalog_quote = await quote_request(db, payload)
    image_ids = [str(item) for item in (payload.get("image_ids") or []) if str(item).strip()]
    maximum = await video_image_limit(db)
    if not 1 <= len(image_ids) <= maximum:
        raise HTTPException(status_code=400, detail=f"请选择 1 到 {maximum} 个参考素材")
    prompt = str(payload.get("prompt") or "").strip()
    if not prompt:
        raise HTTPException(status_code=400, detail="请填写画面描述")
    if len(prompt) > 8000:
        raise HTTPException(status_code=400, detail="画面描述不能超过 8000 字")
    cover_title = str(payload.get("cover_title") or "").strip()
    cover_subtitle = str(payload.get("cover_subtitle") or "").strip()
    if with_cover:
        if not cover_title:
            raise HTTPException(status_code=400, detail="请填写封面标题")
        if not cover_subtitle:
            raise HTTPException(status_code=400, detail="请填写封面副标题")
        if len(cover_title) > 60:
            raise HTTPException(status_code=400, detail="封面标题不能超过 60 字")
        if len(cover_subtitle) > 120:
            raise HTTPException(status_code=400, detail="封面副标题不能超过 120 字")
        require_video_cover_font_fits(title=cover_title, subtitle=cover_subtitle)
    else:
        cover_title = ""
        cover_subtitle = ""
    cover_image_id = str(payload.get("cover_image_id") or "").strip() or image_ids[0]
    if cover_image_id not in image_ids:
        raise HTTPException(status_code=400, detail="封面图片必须是已选参考图之一")

    model_id = str(payload.get("model_id") or "")
    models = (await db.execute(select(VideoModel).where(VideoModel.enabled.is_(True)))).scalars().all()
    model = (
        next((item for item in models if item.id == model_id), None) if model_id else (models[0] if models else None)
    )
    if model is None:
        raise HTTPException(status_code=400, detail="请选择已启用的视频模型")
    if not model.connection_ready:
        missing = "密钥或网关地址" if (model.provider or "") == "keenlight" else "密钥或业务空间"
        raise HTTPException(status_code=400, detail=f"所选模型还没有配置{missing}，暂时不能生成")
    cover_prompt = await pick_random_video_cover_prompt(db) if with_cover else {}
    if with_cover:
        await ensure_cover_backend_for_model(db, await cover_template_image_model(db, cover_prompt.get("variant")))

    options = (await db.execute(select(VideoOption))).scalars().all()
    duration = _pick_option(list(options), "duration", payload.get("duration"))
    aspect = _pick_option(list(options), "aspect", payload.get("aspect"))
    clarity = _pick_option(list(options), "clarity", payload.get("clarity"))
    tags = (await db.execute(select(VideoTag).where(VideoTag.enabled.is_(True)))).scalars().all()
    tag_map = {tag.id: tag for tag in tags}
    selected_tags: list[dict[str, Any]] = []
    for tag_id in payload.get("tag_ids") or []:
        tag = tag_map.get(str(tag_id))
        if tag is None or tag.group_code == "audio":
            raise HTTPException(status_code=400, detail="画面标签不存在或未启用")
        selected_tags.append(_tag_payload(tag))
    combos = (await db.execute(select(VideoTagCombo).where(VideoTagCombo.enabled.is_(True)))).scalars().all()
    combo_name = match_combo_name(combos, [item["id"] for item in selected_tags])
    combo_id = next((combo.id for combo in combos if combo.name == combo_name), "")
    selected_tags, auto_tags = complete_visual_tags(tags, selected_tags)
    prompt = append_auto_tag_prompts(prompt, auto_tags)
    try:
        seconds = int(str(duration.value))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="时长选项必须是秒数") from exc
    source_count = len(image_ids)
    setting = await _setting(db)
    require_subtitle_switch(setting, payload)
    subtitle_enabled, subtitle_lines = _job_subtitle(payload, seconds=seconds, image_count=source_count)
    provider_prompt = (
        f"{compose_video_prompt(prompt, subtitle_enabled=subtitle_enabled)}\n{NO_SOURCE_WATERMARK}".strip()
    )
    subtitle_request = _subtitle_request(setting, subtitle_enabled, subtitle_lines)

    audio = None
    audio_mode = ""
    with_audio = bool(payload.get("with_audio"))
    if with_audio:
        mode = str(payload.get("audio_mode") or "").strip().lower()
        if mode == "auto":
            audio_mode = "auto"
        else:
            audio = await db.get(VideoAudio, str(payload.get("audio_id") or ""))
            if audio is None or not audio.enabled:
                raise HTTPException(status_code=400, detail="请选择一条已启用的音频，或改用 AI 自动生成")
            audio_mode = "library"

    requested_roles = payload.get("image_roles") or {}
    roles = []
    for image_id in image_ids:
        role = str(requested_roles.get(image_id) or "reference")
        roles.append(role if role in {"reference", "first", "last"} else "reference")
    try:
        build_image_media(
            without_cover_only_reference(
                [(role, "https://example.invalid/frame") for role in roles],
                cover_index=image_ids.index(cover_image_id),
            )
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    # 与素材库/生图一致：允许选用企业库等对当前用户可见的共享素材
    images = await _load_video_images(
        db,
        owner_uid=owner_uid,
        image_ids=image_ids,
        roles={image_id: role for image_id, role in zip(image_ids, roles, strict=True)},
    )

    count = catalog_quote["count"]
    unit = catalog_quote["unit_points"]
    audio_points = catalog_quote["audio_points"]
    cover_points = catalog_quote["cover_points"]
    total = catalog_quote["points"]
    company = await _account(db, COMPANY_OWNER)
    personal = await db.get(VideoPointAccount, owner_uid)
    if company.balance < total:
        raise HTTPException(status_code=400, detail=f"账户积分不足，还差 {round(total - company.balance, 2)} 分")
    if personal is not None and personal.balance < total:
        raise HTTPException(status_code=400, detail=f"员工积分不足，还差 {round(total - personal.balance, 2)} 分")

    company.balance = round(company.balance - total, 2)
    company.frozen = round(company.frozen + total, 2)
    if personal is not None:
        personal.balance = round(personal.balance - total, 2)
        personal.frozen = round(personal.frozen + total, 2)

    cover_image = next(item for item in images if item["id"] == cover_image_id)
    batch_id = _new_id("vbatch")
    jobs: list[VideoJob] = []
    for index in range(count):
        job_points = unit + (audio_points if index == 0 else 0) + (cover_points if index == 0 else 0)
        job = VideoJob(
            id=_new_id("vjob"),
            batch_id=batch_id,
            owner_uid=owner_uid,
            status="queued",
            points=round(job_points, 2),
            model_id=model.id,
            request_json={
                "prompt": prompt,
                "provider_prompt": provider_prompt,
                "subtitle": subtitle_request,
                "tag_ids": [item["id"] for item in selected_tags],
                "tags": selected_tags,
                "combo_id": combo_id,
                "combo_name": combo_name,
                "image_ids": image_ids,
                "images": images,
                "watermark": {"image_flags": [bool(item.get("watermark")) for item in images]},
                "options": {
                    "duration": duration.value,
                    "aspect": aspect.value,
                    "clarity": clarity.value,
                    "count": count,
                },
                "with_audio": with_audio,
                "audio_mode": audio_mode,
                "audio_id": None if audio is None else audio.id,
                "provider_audio": audio_mode == "auto",
                "model_name": model.model_name,
                "provider": model.provider,
                "cover": {
                    "enabled": with_cover,
                    "title": cover_title,
                    "subtitle": cover_subtitle,
                    "image_id": cover_image_id if with_cover else "",
                    "asset_id": cover_image.get("asset_id") if with_cover else "",
                    "prompt_variant": cover_prompt.get("variant"),
                    "prompt_body": cover_prompt.get("prompt_body") or "",
                    "points": cover_points if with_cover else 0,
                },
            },
            result_json={"cover": {"status": "queued"}} if with_cover else {},
            progress=0,
        )
        db.add(job)
        jobs.append(job)
        db.add(
            VideoPointLedger(
                id=_new_id("vled"),
                owner_uid=owner_uid,
                source=SOURCE_VIDEO,
                task_id=job.id,
                points=job.points,
                status="frozen",
                summary=f"视频生产冻结 {job.points} 分" + ("（含封面）" if with_cover else ""),
                detail_json={
                    "batch_id": batch_id,
                    "model_name": model.model_name,
                    "cover_points": cover_points,
                    "cover_variant": cover_prompt.get("variant"),
                },
            )
        )
    await db.flush()
    return [job.to_dict() for job in jobs]


def browser_playback_url(bucket_name: str, object_name: str, days: int = 7) -> str:
    storage = get_minio_client()
    signer = getattr(storage, "get_browser_presigned_url", None) or storage.get_presigned_url
    return signer(bucket_name, object_name, days)


def with_browser_playback(job: dict, *, sign_images: bool = True) -> dict:
    result = dict(job.get("result") or {})
    bucket_name = result.get("bucket_name")
    object_name = result.get("object_name")
    if bucket_name and object_name:
        try:
            result["playback_url"] = browser_playback_url(bucket_name, object_name)
        except Exception:
            logger.warning("video playback url refresh failed: %s", job.get("id"))
    cover = dict(result.get("cover") or {})
    cover_bucket = cover.get("bucket_name")
    cover_object = cover.get("object_name")
    if cover_bucket and cover_object:
        try:
            cover["playback_url"] = browser_playback_url(cover_bucket, cover_object)
        except Exception:
            logger.warning("video cover url refresh failed: %s", job.get("id"))
        result["cover"] = cover
    copied = dict(job)
    copied["result"] = result
    request = dict(job.get("request") or job.get("request_json") or {})
    if request.get("cover"):
        copied["cover"] = request["cover"]
    if sign_images:

        def signed_image(item: dict, label: str) -> dict:
            image = dict(item or {})
            image_bucket = image.get("bucket_name")
            image_object = image.get("object_name")
            if image_bucket and image_object:
                try:
                    image["playback_url"] = browser_playback_url(image_bucket, image_object)
                except Exception:
                    logger.warning("video %s url refresh failed: %s/%s", label, job.get("id"), image.get("id"))
            return image

        images = [signed_image(item, "reference image") for item in job.get("images") or request.get("images") or []]
        if images:
            copied["images"] = images
        case_images = [
            signed_image(item, "case image") for item in job.get("case_images") or request.get("case_images") or []
        ]
        if case_images:
            copied["case_images"] = case_images
        portrait = job.get("portrait") or request.get("portrait")
        if portrait:
            copied["portrait"] = signed_image(portrait, "portrait")
    return copied


def job_card_payload(item: dict) -> dict:
    """列表卡片只保留展示和轮询需要的字段。"""
    result = item.get("result") or {}
    cover = result.get("cover") if isinstance(result.get("cover"), dict) else {}
    subtitle = item.get("subtitle") if isinstance(item.get("subtitle"), dict) else {}
    card_cover = {}
    if cover:
        card_cover = {
            "status": cover.get("status"),
            "bucket_name": cover.get("bucket_name"),
            "object_name": cover.get("object_name"),
            "playback_url": cover.get("playback_url"),
            "error_message": cover.get("error_message"),
        }
    return {
        "id": item.get("id"),
        "status": item.get("status"),
        "progress": item.get("progress"),
        "points": item.get("points"),
        "kind": item.get("kind") or "",
        "creation_mode": item.get("creation_mode") or "",
        "error_message": item.get("error_message"),
        "prompt": item.get("prompt") or "",
        "narration": item.get("narration") or "",
        "script": item.get("script") or "",
        "use_likeness": bool(item.get("use_likeness")),
        "use_own_voice": bool(item.get("use_own_voice")),
        "with_audio": bool(item.get("with_audio")),
        "options": item.get("options") or {},
        "subtitle": {"enabled": bool(subtitle.get("enabled"))},
        "created_at": item.get("created_at"),
        "updated_at": item.get("updated_at"),
        "creator_store": item.get("creator_store") or "",
        "creator_name": item.get("creator_name") or "",
        "creator_role": item.get("creator_role") or "",
        "result": {
            "bucket_name": result.get("bucket_name"),
            "object_name": result.get("object_name"),
            "playback_url": result.get("playback_url"),
            "cover": card_cover,
        },
        "combo_name": item.get("combo_name") or "",
        "poster_url": item.get("poster_url") or "",
    }


async def start_video_cover_job(db: AsyncSession, *, user: User, video_job_id: str) -> dict[str, Any]:
    """Create and enqueue an AI cover job linked to a video job."""
    from yuxi.content_cover.schemas import CoverGenerateCreate
    from yuxi.services.ai_cover_template_service import cover_template_image_model, pick_random_video_cover_prompt
    from yuxi.services.content_cover_service import create_cover_generate_job

    job = await db.get(VideoJob, video_job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="视频任务不存在")
    request = dict(job.request_json or {})
    cover = dict(request.get("cover") or {})
    title = str(cover.get("title") or "").strip()
    subtitle = str(cover.get("subtitle") or "").strip()
    if not title or not subtitle:
        raise HTTPException(status_code=400, detail="封面标题和副标题不能为空")
    require_video_cover_font_fits(title=title, subtitle=subtitle)
    asset_id = str(cover.get("asset_id") or "").strip()
    if not asset_id:
        image_id = str(cover.get("image_id") or "").strip()
        images = request.get("images") or []
        matched = next((item for item in images if item.get("id") == image_id), None)
        asset_id = str((matched or {}).get("asset_id") or "").strip()
    if not asset_id:
        raise HTTPException(status_code=400, detail="封面图片不可用")
    prompt_body = str(cover.get("prompt_body") or "").strip()
    prompt_variant = str(cover.get("prompt_variant") or "").strip()
    if not prompt_body:
        selected = await pick_random_video_cover_prompt(db)
        prompt_body = selected.get("prompt_body") or ""
        prompt_variant = selected.get("variant") or ""
        cover["prompt_body"] = prompt_body
        cover["prompt_variant"] = prompt_variant
        request["cover"] = cover
        job.request_json = request

    image_model = await cover_template_image_model(db, prompt_variant)
    await ensure_cover_backend_for_model(db, image_model)
    cover_provider = "ark" if image_model else "image2"

    def _reset_cover_result(*, provider: str, cover_job_id: str = "", source_asset_id: str = "") -> dict[str, Any]:
        previous = dict((job.result_json or {}).get("cover") or {})
        next_cover = {
            "status": "queued",
            "provider": provider,
            "error_message": None,
            "source_asset_id": source_asset_id or previous.get("source_asset_id") or asset_id,
        }
        if cover_job_id:
            next_cover["job_id"] = cover_job_id
        # 清掉旧成品，避免前端继续展示上一张封面、看不到重试进度
        for key in ("playback_url", "bucket_name", "object_name", "asset_id"):
            previous.pop(key, None)
            next_cover.pop(key, None)
        return next_cover

    result = dict(job.result_json or {})
    result["cover"] = _reset_cover_result(provider=cover_provider, source_asset_id=asset_id)
    job.result_json = result
    await db.flush()
    payload = CoverGenerateCreate(
        mode="image_to_image",
        source_asset_ids=[asset_id],
        title=title,
        subtitle=subtitle,
        render_copy_with_image2=True,
        prompt=prompt_body,
        size="1080x1920",
        parameters={
            "ai_cover_prompt_variant": prompt_variant,
            "video_job_id": job.id,
            "cover_kind": "video",
        },
        idempotency_key=f"video-cover-{job.id}-{uuid.uuid4().hex[:12]}",
    )
    created = await create_cover_generate_job(db, user, payload)
    cover_job = created.get("job") or {}
    result = dict(job.result_json or {})
    result["cover"] = {
        **_reset_cover_result(
            provider=cover_provider, cover_job_id=str(cover_job.get("id") or ""), source_asset_id=asset_id
        ),
        "status": cover_job.get("status") or "queued",
        "job_id": cover_job.get("id"),
        "model": str(cover_job.get("model") or ""),
    }
    job.result_json = result
    await db.flush()
    return created


async def regenerate_video_cover(db: AsyncSession, *, user: User, video_job_id: str) -> dict[str, Any]:
    setting = await _setting(db)
    cover_points = float(getattr(setting, "cover_points", 8) or 0)
    job = await db.get(VideoJob, video_job_id)
    if job is None or job.owner_uid != user.uid:
        # admin may also regenerate; router checks
        if job is None:
            raise HTTPException(status_code=404, detail="视频任务不存在")
    company = await _account(db, COMPANY_OWNER)
    personal = await db.get(VideoPointAccount, job.owner_uid)
    if cover_points > 0:
        if company.balance < cover_points:
            raise HTTPException(
                status_code=400, detail=f"账户积分不足，还差 {round(cover_points - company.balance, 2)} 分"
            )
        if personal is not None and personal.balance < cover_points:
            raise HTTPException(
                status_code=400, detail=f"员工积分不足，还差 {round(cover_points - personal.balance, 2)} 分"
            )
        company.balance = round(company.balance - cover_points, 2)
        company.frozen = round(company.frozen + cover_points, 2)
        if personal is not None:
            personal.balance = round(personal.balance - cover_points, 2)
            personal.frozen = round(personal.frozen + cover_points, 2)
        db.add(
            VideoPointLedger(
                id=_new_id("vled"),
                owner_uid=job.owner_uid,
                source=SOURCE_VIDEO,
                task_id=job.id,
                points=cover_points,
                status="frozen",
                summary=f"视频封面重试冻结 {cover_points} 分",
                detail_json={"kind": "cover_retry"},
            )
        )
        job.points = round(float(job.points) + cover_points, 2)
    request = dict(job.request_json or {})
    cover = dict(request.get("cover") or {})
    from yuxi.services.ai_cover_template_service import pick_random_video_cover_prompt

    selected = await pick_random_video_cover_prompt(db, exclude_variant=str(cover.get("prompt_variant") or ""))
    cover["prompt_body"] = selected.get("prompt_body") or ""
    cover["prompt_variant"] = selected.get("variant") or ""
    cover["points"] = cover_points
    request["cover"] = cover
    job.request_json = request
    await db.flush()
    return await start_video_cover_job(db, user=user, video_job_id=video_job_id)


async def merge_video_job_result(
    db: AsyncSession,
    video_job_id: str,
    patch: dict[str, Any],
) -> None:
    """顶层 JSON 合并写入，避免视频提交/轮询与封面任务互相覆盖 result_json。"""
    import json

    await db.flush()
    await db.execute(
        text(
            """
            UPDATE video_jobs
            SET result_json = (COALESCE(result_json::jsonb, '{}'::jsonb) || CAST(:patch AS jsonb)),
                updated_at = :updated_at
            WHERE id = :id
            """
        ),
        {
            "id": video_job_id,
            "patch": json.dumps(patch, ensure_ascii=False),
            "updated_at": utc_now_naive(),
        },
    )
    job = await db.get(VideoJob, video_job_id)
    if job is not None:
        await db.refresh(job, attribute_names=["result_json", "updated_at"])


async def _save_video_cover_to_material_library(
    db: AsyncSession,
    *,
    job: VideoJob,
    asset: ContentCoverAsset,
    cover_job_id: str,
) -> str | None:
    """封面成品写入本人「AI生图图库」，本人可见；管理员可在员工生图图库查看。"""
    from sqlalchemy import select

    from yuxi.services.material_library_service import create_library_item_for_asset
    from yuxi.services.personal_gallery_settings import load_personal_gallery_settings, require_personal_gallery
    from yuxi.services.personal_materials import folder_categories

    user = await db.scalar(
        select(User).where(User.uid == job.owner_uid, User.is_deleted == 0, User.deleted_at.is_(None))
    )
    if user is None:
        return None
    require_personal_gallery(await load_personal_gallery_settings(db), "generated")
    gallery = (await folder_categories(db, user))["generated"][0]
    request_cover = dict((job.request_json or {}).get("cover") or {})
    title = str(request_cover.get("title") or "").strip() or "视频封面"
    item = await create_library_item_for_asset(
        db,
        asset=asset,
        material_type="image",
        name=title[:120],
        category=gallery.id,
        category_owner_uid=gallery.owner_uid,
        metadata={
            "source": "video_production",
            "source_folder": "generated",
            "video_job_id": job.id,
            "cover_job_id": cover_job_id,
        },
    )
    asset.metadata_json = {
        **(asset.metadata_json or {}),
        "source": "video_production",
        "source_folder": "generated",
        "video_job_id": job.id,
        "cover_job_id": cover_job_id,
        "material_item_id": item.id,
    }
    return item.id


async def apply_cover_job_result(
    db: AsyncSession,
    *,
    video_job_id: str,
    cover_job_id: str,
    status: str,
    asset_ids: list[str] | None = None,
    error_message: str | None = None,
) -> None:
    job = await db.get(VideoJob, video_job_id)
    if job is None:
        return
    await db.refresh(job)
    cover = dict((job.result_json or {}).get("cover") or {})
    cover["job_id"] = cover_job_id
    cover["status"] = status
    if error_message:
        cover["error_message"] = error_message
    if status == "succeeded" and asset_ids:
        asset = await db.get(ContentCoverAsset, asset_ids[0])
        if asset is not None:
            cover["asset_id"] = asset.id
            cover["bucket_name"] = asset.bucket_name
            cover["object_name"] = asset.object_name
            asset_model = str((asset.metadata_json or {}).get("model") or "").strip()
            if asset_model:
                cover["model"] = asset_model
            try:
                cover["playback_url"] = browser_playback_url(asset.bucket_name, asset.object_name)
            except Exception:
                logger.warning("video cover playback url failed: %s", video_job_id)
            try:
                material_item_id = await _save_video_cover_to_material_library(
                    db, job=job, asset=asset, cover_job_id=cover_job_id
                )
                if material_item_id:
                    cover["material_item_id"] = material_item_id
            except Exception:
                logger.exception("video cover material library save failed: %s", video_job_id)
        cover.pop("error_message", None)
        await _settle_cover_points(db, job)
    elif status == "failed":
        await _settle_cover_points(db, job)
    if not str(cover.get("model") or "").strip() and cover_job_id:
        cover_job = await db.get(ContentCoverJob, cover_job_id)
        if cover_job is not None and str(cover_job.model or "").strip():
            cover["model"] = str(cover_job.model).strip()
    await merge_video_job_result(db, video_job_id, {"cover": cover})


async def _settle_cover_points(db: AsyncSession, job: VideoJob) -> None:
    rows = (
        (
            await db.execute(
                select(VideoPointLedger).where(
                    VideoPointLedger.task_id == job.id,
                    VideoPointLedger.status == "frozen",
                )
            )
        )
        .scalars()
        .all()
    )
    if not rows:
        return
    # Cover retry ledgers settle independently; initial freeze settles with video charge_job_points.
    for ledger in rows:
        detail = ledger.detail_json or {}
        if detail.get("kind") != "cover_retry":
            continue
        ledger.status = "settled"
        ledger.summary = f"视频封面重试实扣 {ledger.points} 分"
        company = await _account(db, COMPANY_OWNER)
        company.frozen = round(max(0.0, company.frozen - float(ledger.points)), 2)
        personal = await db.get(VideoPointAccount, job.owner_uid)
        if personal is not None:
            personal.frozen = round(max(0.0, personal.frozen - float(ledger.points)), 2)


async def _job_creators(db: AsyncSession, owner_uids: set[str]) -> dict[str, dict[str, str]]:
    uids = {uid for uid in owner_uids if uid}
    if not uids:
        return {}
    rows = (
        await db.execute(
            select(User.uid, User.username, User.role, Department.name)
            .outerjoin(Department, User.department_id == Department.id)
            .where(User.uid.in_(uids))
        )
    ).all()
    return {
        uid: {"name": username or "", "role": role or "", "store": store or ""} for uid, username, role, store in rows
    }


def card_poster_url(item: dict) -> str:
    cover = ((item.get("result") or {}).get("cover") or {}) if isinstance(item.get("result"), dict) else {}
    if cover.get("status") == "succeeded" and cover.get("playback_url"):
        return str(cover.get("playback_url") or "")
    for image in [*(item.get("images") or []), *(item.get("case_images") or [])]:
        if not isinstance(image, dict):
            continue
        if image.get("playback_url"):
            return str(image.get("playback_url") or "")
        bucket_name = image.get("bucket_name")
        object_name = image.get("object_name")
        if bucket_name and object_name:
            try:
                return browser_playback_url(bucket_name, object_name)
            except Exception:
                logger.warning("video card poster url refresh failed: %s", item.get("id"))
    return ""


def _decorate_job(
    row: VideoJob,
    creators: dict[str, dict[str, str]],
    *,
    card: bool,
    combos: Sequence[VideoTagCombo] | None = None,
) -> dict:
    item = with_browser_playback(row.to_dict(), sign_images=not card)
    creator = creators.get(row.owner_uid) or {}
    item["creation_mode"] = "口播视频" if (row.request_json or {}).get("kind") == "talking" else "自由创作"
    item["creator_store"] = creator.get("store") or ""
    item["creator_name"] = creator.get("name") or ""
    item["creator_role"] = creator.get("role") or ""
    item["combo_name"] = match_combo_name(
        combos or [],
        item.get("tag_ids") or (row.request_json or {}).get("tag_ids") or [],
        item.get("combo_name") or "",
    )
    if card:
        item["poster_url"] = card_poster_url(item)
        return job_card_payload(item)
    return item


async def get_job(db: AsyncSession, job_id: str, *, actor_uid: str, is_admin: bool) -> dict:
    row = await db.get(VideoJob, job_id)
    if row is None or (not is_admin and row.owner_uid != actor_uid):
        raise HTTPException(status_code=404, detail="视频任务不存在")
    creators = await _job_creators(db, {row.owner_uid})
    combos = (await db.execute(select(VideoTagCombo))).scalars().all()
    return _decorate_job(row, creators, card=False, combos=combos)


async def list_jobs(
    db: AsyncSession,
    *,
    owner_uid: str | None,
    status: str | None,
    limit: int = 50,
    offset: int = 0,
    kind: str = "production",
    card: bool = False,
) -> list[dict]:
    query = select(VideoJob).order_by(VideoJob.created_at.desc()).offset(max(0, offset)).limit(limit)
    if owner_uid:
        query = query.where(VideoJob.owner_uid == owner_uid)
    if status and status != "all":
        query = query.where(VideoJob.status == status)
    job_kind = VideoJob.request_json["kind"].as_string()
    if kind == "all":
        pass
    elif kind == "talking":
        query = query.where(job_kind == "talking")
    else:
        query = query.where(or_(job_kind.is_(None), job_kind != "talking"))
    rows = (await db.execute(query)).scalars().all()
    creators = await _job_creators(db, {row.owner_uid for row in rows})
    combos = (await db.execute(select(VideoTagCombo))).scalars().all()
    return [_decorate_job(row, creators, card=card, combos=combos) for row in rows]


def _reusable_cover_result(cover: dict[str, Any] | None) -> dict[str, Any] | None:
    data = dict(cover or {})
    if data.get("status") != "succeeded":
        return None
    if not (data.get("asset_id") and data.get("bucket_name") and data.get("object_name")):
        return None
    return {
        "status": "succeeded",
        "provider": data.get("provider"),
        "asset_id": data.get("asset_id"),
        "bucket_name": data.get("bucket_name"),
        "object_name": data.get("object_name"),
        "playback_url": data.get("playback_url"),
        "source_asset_id": data.get("source_asset_id"),
        "material_item_id": data.get("material_item_id"),
        "job_id": data.get("job_id"),
        "model": data.get("model") or "",
        "reused": True,
    }


async def regenerate_job(db: AsyncSession, *, job_id: str, actor_uid: str, is_admin: bool) -> list[dict]:
    job = await db.get(VideoJob, job_id)
    if job is None or (not is_admin and job.owner_uid != actor_uid):
        raise HTTPException(status_code=404, detail="视频任务不存在")
    if job.status != "failed":
        raise HTTPException(status_code=400, detail="只有生成失败的任务可以重新生成")
    request = dict(job.request_json or {})
    if request.get("kind") == "talking":
        raise HTTPException(status_code=400, detail="口播任务请在口播视频页面重新生成")
    options = request.get("options") or {}
    cover = request.get("cover") or {}
    reusable_cover = _reusable_cover_result((job.result_json or {}).get("cover"))
    payload = {
        "model_id": job.model_id,
        "prompt": request.get("prompt") or "",
        "image_ids": request.get("image_ids") or [],
        "image_roles": {item.get("id"): item.get("role") or "reference" for item in request.get("images") or []},
        "tag_ids": request.get("tag_ids") or [],
        "combo_id": request.get("combo_id") or "",
        "duration": options.get("duration"),
        "aspect": options.get("aspect"),
        "clarity": options.get("clarity"),
        "count": "1",
        "with_audio": bool(request.get("with_audio")),
        "audio_mode": request.get("audio_mode") or ("auto" if request.get("provider_audio") else None),
        "audio_id": request.get("audio_id"),
        "cover_title": cover.get("title") or "",
        "cover_subtitle": cover.get("subtitle") or "",
        "cover_image_id": cover.get("image_id") or "",
        "with_cover": cover.get("enabled") is not False
        and bool(str(cover.get("title") or "").strip() and str(cover.get("subtitle") or "").strip()),
    }
    subtitle = request.get("subtitle") or {}
    if isinstance(subtitle, dict) and "enabled" in subtitle:
        payload["subtitle_enabled"] = bool(subtitle.get("enabled"))
        payload["subtitle_text"] = subtitle.get("text") or ""
        payload["subtitle_lines"] = list(subtitle.get("lines") or [])
    created = await create_jobs(db, owner_uid=job.owner_uid, payload=payload)
    if reusable_cover is None:
        return created
    reused: list[dict] = []
    for item in created:
        row = await db.get(VideoJob, item["id"])
        if row is None:
            reused.append(item)
            continue
        await merge_video_job_result(db, row.id, {"cover": {**reusable_cover, "reused_from_job_id": job.id}})
        await db.refresh(row)
        reused.append(with_browser_playback(row.to_dict()))
    return reused


async def cancel_job(db: AsyncSession, *, job_id: str, owner_uid: str) -> dict:
    job = await db.get(VideoJob, job_id)
    if job is None or job.owner_uid != owner_uid:
        raise HTTPException(status_code=404, detail="视频任务不存在")
    if job.status not in {"queued", "preparing"} or job.provider_task_id:
        raise HTTPException(status_code=400, detail="只有准备中或排队、尚未提交给模型的任务可以取消并退回积分")
    await release_job_points(db, job, summary="准备/排队中取消，积分退回")
    job.status = "cancelled"
    job.updated_at = utc_now_naive()
    await db.flush()
    return job.to_dict()


async def release_job_points(db: AsyncSession, job: VideoJob, *, summary: str) -> None:
    await _settle_job_points(db, job, status="released", summary=summary, refund=True)


async def charge_job_points(db: AsyncSession, job: VideoJob, *, summary: str) -> None:
    await _settle_job_points(db, job, status="settled", summary=summary, refund=False)


def video_job_freeze_ledgers(rows: Sequence[VideoPointLedger]) -> list[VideoPointLedger]:
    """封面重试单独结算，视频任务只处理自身冻结记录。"""
    return [row for row in rows if (row.detail_json or {}).get("kind") != "cover_retry"]


async def _settle_job_points(db: AsyncSession, job: VideoJob, *, status: str, summary: str, refund: bool) -> None:
    rows = (
        (
            await db.execute(
                select(VideoPointLedger).where(
                    VideoPointLedger.task_id == job.id,
                    VideoPointLedger.source == SOURCE_VIDEO,
                    VideoPointLedger.status == "frozen",
                )
            )
        )
        .scalars()
        .all()
    )
    ledgers = video_job_freeze_ledgers(rows)
    if not ledgers:
        return
    company = await _account(db, COMPANY_OWNER)
    personal = await db.get(VideoPointAccount, job.owner_uid)
    for ledger in ledgers:
        points = float(ledger.points)
        company.frozen = round(company.frozen - points, 2)
        if personal is not None:
            personal.frozen = round(personal.frozen - points, 2)
        if refund:
            company.balance = round(company.balance + points, 2)
            if personal is not None:
                personal.balance = round(personal.balance + points, 2)
        ledger.status = status
        ledger.summary = summary
    await db.flush()
