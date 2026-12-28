"""管理员新增的 AI 封面模板。"""

from __future__ import annotations

import re
import uuid
from pathlib import Path
from typing import Any

from fastapi import HTTPException, UploadFile
from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from yuxi.content_cover.ai_cover_prompt import (
    AiCoverJobSelection,
    ai_cover_eligible_variants,
    materialize_ai_cover_prompt,
    resolve_ai_cover_variant,
    select_ai_cover_prompt,
)
from yuxi.content_cover.ai_cover_prompt_catalog import list_ai_cover_manage_catalog, specs_for_content_type
from yuxi.services.content_type_service import ensure_default_content_types
from yuxi.storage.postgres.models_business import User
from yuxi.storage.postgres.models_content import (
    COVER_KIND_IMAGE_TEXT,
    COVER_KIND_VIDEO,
    AiCoverCatalogOverride,
    AiCoverTemplate,
    ContentType,
    normalize_cover_kind,
)

_CUSTOM_ID = re.compile(r"^c[0-9a-f]{16}$")
DOT_CENTER_COVER_ID = "cd07ce47e00000001"
DOT_CENTER_COVER_NAME = "· 客厅 ·"
DOT_CENTER_COVER_PROMPT = (
    "第一行主标题大字：客厅\n"
    "把主标题画成「· 客厅 ·」：两侧各一个间隔号，左右居中。\n"
    "字体用思源黑体，白色文字，黑色投影，不要描边。\n"
    "文字底部离画面底部 35%。\n"
    "不要副标题，不要其他文字、Logo 或水印。\n"
    "视频成片里这行字出现时透明度从 0 到 100，结束时再淡出。"
)
_ALLOWED_SUFFIXES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}
_MAX_IMAGE_BYTES = 10 * 1024 * 1024
_MAX_PROMPT_CHARS = 20000
MP_AI_COVER_PREVIEW_PREFIX = "/api/mp/content/ai-cover-prompts"


def _content_type_applies(content_type_names: list[str], wanted_name: str) -> bool:
    wanted = wanted_name.strip()
    if not wanted:
        return True
    names = [name.strip() for name in content_type_names if str(name).strip()]
    if not names:
        return True
    return wanted in names


def is_custom_cover_id(variant: str | None) -> bool:
    return bool(_CUSTOM_ID.fullmatch((variant or "").strip().lower()))


def cover_upload_name(filename: str | None) -> str:
    name = Path(str(filename or "").replace("\\", "/")).name.strip()
    if not name or name in {".", ".."} or "/" in name:
        raise _cover_error(422, "AI_COVER_FILE_INVALID", "请上传封面模板图片")
    suffix = Path(name).suffix.lower()
    if suffix not in _ALLOWED_SUFFIXES:
        raise _cover_error(422, "AI_COVER_FILE_TYPE", "封面模板仅支持 PNG、JPG、WebP")
    return name


def _cover_error(status_code: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status_code, detail={"error": {"code": code, "message": message}})


def _clean_text(value: str, *, field: str, limit: int) -> str:
    text = value.strip()
    if not text:
        raise _cover_error(422, "AI_COVER_FIELD_REQUIRED", f"请输入{field}")
    if len(text) > limit:
        raise _cover_error(422, "AI_COVER_FIELD_TOO_LONG", f"{field}不能超过 {limit} 个字")
    return text


async def ensure_cover_kind_columns(db: AsyncSession) -> None:
    connection = await db.connection()
    if connection.dialect.name != "postgresql":
        return
    await db.execute(
        text(
            "ALTER TABLE IF EXISTS ai_cover_templates "
            f"ADD COLUMN IF NOT EXISTS cover_kind VARCHAR(32) NOT NULL DEFAULT '{COVER_KIND_IMAGE_TEXT}'"
        )
    )
    await db.execute(
        text(
            "ALTER TABLE IF EXISTS ai_cover_catalog_overrides "
            f"ADD COLUMN IF NOT EXISTS cover_kind VARCHAR(32) NOT NULL DEFAULT '{COVER_KIND_IMAGE_TEXT}'"
        )
    )


async def list_custom_cover_prompts(
    db: AsyncSession,
    *,
    content_type_name: str = "",
    enabled_only: bool = True,
    cover_kind: str | None = COVER_KIND_IMAGE_TEXT,
) -> list[dict]:
    await ensure_cover_kind_columns(db)
    query = select(AiCoverTemplate).order_by(AiCoverTemplate.created_at.desc())
    if enabled_only:
        query = query.where(AiCoverTemplate.enabled.is_(True))
    result = await db.execute(query)
    wanted = content_type_name.strip()
    wanted_kind = None if cover_kind is None else normalize_cover_kind(cover_kind)
    prompts = []
    for row in result.scalars().all():
        if wanted_kind is not None and normalize_cover_kind(row.cover_kind) != wanted_kind:
            continue
        names = list(row.content_type_names or [])
        if wanted_kind != COVER_KIND_VIDEO and not _content_type_applies(names, wanted):
            continue
        prompts.append(row.to_catalog_dict())
    return prompts


def catalog_cover_variants() -> set[str]:
    return {spec.variant for spec in specs_for_content_type(content_type_name="装修案例分享")}


def merge_catalog_item(item: dict, override: AiCoverCatalogOverride | None) -> dict | None:
    if override is None:
        kind = normalize_cover_kind(item.get("cover_kind"))
        return {
            **item,
            "enabled": True,
            "cover_kind": kind,
            "cover_kind_label": "视频" if kind == COVER_KIND_VIDEO else "图文",
        }
    if override.hidden:
        return None
    merged = dict(item)
    if item.get("variant") == "smart-random":
        merged["label"] = override.name
    else:
        merged["title"] = override.name
    # A status-only override inherits the native prompt builder and its catalog preview.
    merged["prompt_body"] = override.prompt or item.get("prompt_body", "")
    merged["content_type_names"] = list(override.content_type_names or [])
    kind = normalize_cover_kind(override.cover_kind or item.get("cover_kind"))
    merged["cover_kind"] = kind
    merged["cover_kind_label"] = "视频" if kind == COVER_KIND_VIDEO else "图文"
    merged["enabled"] = True if item.get("variant") == "smart-random" else override.enabled
    return merged


async def _override_map(db: AsyncSession) -> dict[str, AiCoverCatalogOverride]:
    result = await db.execute(select(AiCoverCatalogOverride))
    return {row.variant: row for row in result.scalars().all()}


async def unavailable_catalog_variants(db: AsyncSession, *, content_type_name: str = "") -> frozenset[str]:
    overrides = await _override_map(db)
    wanted = content_type_name.strip()
    unavailable = {
        variant
        for variant, row in overrides.items()
        if row.hidden
        or not row.enabled
        or (row.prompt.strip() and not _content_type_applies(list(row.content_type_names or []), wanted))
    }
    # Legacy styles absent from management cannot bypass the managed availability rules.
    unavailable.update(set(ai_cover_eligible_variants(content_type_name="装修案例分享")) - catalog_cover_variants())
    return frozenset(unavailable)


async def apply_catalog_overrides(
    db: AsyncSession,
    prompts: list[dict],
    *,
    content_type_name: str = "",
    enabled_only: bool = True,
    cover_kind: str | None = COVER_KIND_IMAGE_TEXT,
    overrides: dict[str, AiCoverCatalogOverride] | None = None,
) -> list[dict]:
    await ensure_cover_kind_columns(db)
    if overrides is None:
        overrides = await _override_map(db)
    wanted = content_type_name.strip()
    wanted_kind = None if cover_kind is None else normalize_cover_kind(cover_kind)
    visible: list[dict] = []
    for item in prompts:
        variant = str(item.get("variant") or "")
        override = overrides.get(variant)
        merged = merge_catalog_item(item, override)
        if merged is None:
            continue
        if wanted_kind is not None and normalize_cover_kind(merged.get("cover_kind")) != wanted_kind:
            continue
        if enabled_only and not merged["enabled"]:
            continue
        names = list(merged.get("content_type_names") or [])
        if (
            wanted_kind != COVER_KIND_VIDEO
            and override is not None
            and override.prompt.strip()
            and not _content_type_applies(names, wanted)
        ):
            continue
        visible.append(merged)
    if enabled_only:
        has_random_candidate = any(
            item["variant"] != "smart-random" and item.get("selectable", True) for item in visible
        )
        for item in visible:
            if item["variant"] == "smart-random":
                item["selectable"] = has_random_candidate
    return visible


def _mp_ai_cover_prompt_items(
    catalog: list[dict],
    custom: list[dict],
) -> list[dict[str, Any]]:
    prompts: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in [*catalog, *custom]:
        variant = str(item.get("variant") or "").strip()
        if not variant or variant in seen:
            continue
        seen.add(variant)
        prompts.append(
            {
                **item,
                "preview_url": f"{MP_AI_COVER_PREVIEW_PREFIX}/{variant}/preview.png",
            }
        )
    return prompts


async def list_mp_ai_cover_prompts(
    db: AsyncSession,
    *,
    content_type_code: str = "",
    content_type_name: str = "",
) -> dict[str, Any]:
    from yuxi.services.ai_cover_prompt_catalog_service import list_ai_cover_prompt_catalog

    data = await list_ai_cover_prompt_catalog(
        content_type_code=content_type_code,
        content_type_name=content_type_name,
    )
    catalog = await apply_catalog_overrides(
        db,
        data.get("prompts") or [],
        content_type_name=content_type_name,
    )
    custom = await list_custom_cover_prompts(db, content_type_name=content_type_name)
    return {
        "prompts": _mp_ai_cover_prompt_items(catalog, custom),
        "oss_prefix": data.get("oss_prefix"),
    }


async def list_mp_ai_cover_prompts_by_type_code(
    db: AsyncSession,
    content_types: list[dict[str, Any]],
) -> dict[str, list[dict[str, Any]]]:
    from yuxi.services.ai_cover_prompt_catalog_service import list_ai_cover_prompt_catalog

    overrides = await _override_map(db)
    custom_rows = (
        (
            await db.execute(
                select(AiCoverTemplate)
                .where(AiCoverTemplate.enabled.is_(True))
                .order_by(AiCoverTemplate.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    by_code: dict[str, list[dict[str, Any]]] = {}
    for content_type in content_types:
        code = str(content_type.get("type_code") or "").strip()
        name = str(content_type.get("name") or "").strip()
        if not code:
            continue
        data = await list_ai_cover_prompt_catalog(content_type_code=code, content_type_name=name)
        catalog = await apply_catalog_overrides(
            db,
            data.get("prompts") or [],
            content_type_name=name,
            overrides=overrides,
        )
        custom = [
            row.to_catalog_dict()
            for row in custom_rows
            if _content_type_applies(list(row.content_type_names or []), name)
        ]
        by_code[code] = _mp_ai_cover_prompt_items(catalog, custom)
    return by_code


def dot_center_cover_preview() -> bytes:
    """竖版示例图：深色底上画「· 客厅 ·」，位置和成片点题一致。"""
    import io

    from PIL import Image

    from yuxi.video.subtitles import render_subtitle_overlay, subtitle_style

    width, height = 540, 960
    overlay = Image.open(io.BytesIO(render_subtitle_overlay(width, height, "客厅", subtitle_style("dot-center"))))
    canvas = Image.new("RGB", (width, height), (36, 32, 28))
    canvas.paste(overlay, mask=overlay.getchannel("A"))
    output = io.BytesIO()
    canvas.save(output, format="PNG")
    return output.getvalue()


async def ensure_video_cover_canvas_prompts(db: AsyncSession) -> None:
    """视频封面模板若仍写 3:4 / 1440，改成 1080×1920 / 9:16。图文封面不改。"""
    from yuxi.video.service import normalize_video_cover_prompt

    await ensure_cover_kind_columns(db)
    result = await db.execute(select(AiCoverTemplate).where(AiCoverTemplate.cover_kind == COVER_KIND_VIDEO))
    changed = False
    for row in result.scalars().all():
        rewritten = normalize_video_cover_prompt(row.prompt)
        if rewritten and rewritten != row.prompt:
            row.prompt = rewritten
            changed = True
    if changed:
        await db.flush()


async def ensure_dot_center_video_cover(db: AsyncSession) -> None:
    """封面管理里的内置视频模板。已存在则不覆盖管理员改过的名称、提示词和图片。删除后不再补回。"""
    await ensure_cover_kind_columns(db)
    existing = await db.get(AiCoverTemplate, DOT_CENTER_COVER_ID)
    if existing is not None:
        return
    tombstone = await db.get(AiCoverCatalogOverride, DOT_CENTER_COVER_ID)
    if tombstone is not None and tombstone.hidden:
        return
    row = AiCoverTemplate(
        id=DOT_CENTER_COVER_ID,
        name=DOT_CENTER_COVER_NAME,
        prompt=DOT_CENTER_COVER_PROMPT,
        enabled=True,
        cover_kind=COVER_KIND_VIDEO,
        content_type_names=[],
        file_name="dot-center-living-room.png",
        media_type="image/png",
        image=dot_center_cover_preview(),
        created_by="system",
    )
    try:
        async with db.begin_nested():
            db.add(row)
            await db.flush()
    except IntegrityError:
        return


async def list_managed_covers(db: AsyncSession, *, cover_kind: str | None = None) -> dict:
    await ensure_dot_center_video_cover(db)
    await ensure_video_cover_canvas_prompts(db)
    catalog = list_ai_cover_manage_catalog()["covers"]
    visible = await apply_catalog_overrides(db, catalog, enabled_only=False, cover_kind=cover_kind)
    custom = await list_custom_cover_prompts(db, enabled_only=False, cover_kind=cover_kind)
    return {"covers": [*custom, *visible]}


async def list_video_cover_prompts(db: AsyncSession) -> list[dict]:
    """Enabled custom prompts marked for video covers."""
    await ensure_dot_center_video_cover(db)
    await ensure_video_cover_canvas_prompts(db)
    return await list_custom_cover_prompts(db, enabled_only=True, cover_kind=COVER_KIND_VIDEO)


async def pick_random_video_cover_prompt(db: AsyncSession, *, exclude_variant: str = "") -> dict:
    import random

    prompts = await list_video_cover_prompts(db)
    selectable = [item for item in prompts if item.get("selectable", True) and item.get("prompt_body")]
    if not selectable:
        raise _cover_error(422, "VIDEO_COVER_UNAVAILABLE", "还没有可用的视频封面提示词，请先在封面管理中新增并启用")
    excluded = str(exclude_variant or "").strip()
    if excluded:
        others = [item for item in selectable if str(item.get("variant") or "") != excluded]
        if others:
            selectable = others
    return random.choice(selectable)


async def update_ai_cover_status(db: AsyncSession, cover_id: str, *, enabled: bool) -> dict:
    cover_id = cover_id.strip().lower()
    if cover_id == "smart-random":
        raise _cover_error(422, "AI_COVER_STATUS_UNSUPPORTED", "智能随机适配不支持启用或禁用")
    if is_custom_cover_id(cover_id):
        row = await db.scalar(select(AiCoverTemplate).where(AiCoverTemplate.id == cover_id).with_for_update())
        if row is None:
            raise _cover_error(404, "AI_COVER_NOT_FOUND", "封面不存在")
    else:
        item = next((item for item in list_ai_cover_manage_catalog()["covers"] if item["variant"] == cover_id), None)
        if item is None:
            raise _cover_error(404, "AI_COVER_NOT_FOUND", "封面不存在")
        row = await db.scalar(
            select(AiCoverCatalogOverride).where(AiCoverCatalogOverride.variant == cover_id).with_for_update()
        )
        if row is not None and row.hidden:
            raise _cover_error(404, "AI_COVER_NOT_FOUND", "封面不存在或已删除")
        if row is None:
            await db.execute(
                insert(AiCoverCatalogOverride)
                .values(variant=cover_id, name=item["title"], prompt="", content_type_names=item["content_type_names"])
                .on_conflict_do_nothing(index_elements=[AiCoverCatalogOverride.variant])
            )
            row = await db.scalar(
                select(AiCoverCatalogOverride).where(AiCoverCatalogOverride.variant == cover_id).with_for_update()
            )
            if row.hidden:
                raise _cover_error(404, "AI_COVER_NOT_FOUND", "封面不存在或已删除")
    row.enabled = enabled
    await db.flush()
    return {"cover": {"variant": cover_id, "enabled": row.enabled}}


async def require_ai_cover_available(db: AsyncSession, variant: str, *, content_type_name: str = "") -> None:
    cover_id = variant.strip().lower()
    if is_custom_cover_id(cover_id):
        row = await db.get(AiCoverTemplate, cover_id)
        deleted = row is None
    else:
        if cover_id not in catalog_cover_variants() or cover_id == "smart-random":
            raise _cover_error(422, "AI_COVER_INVALID", "请选择有效的 AI 封面模板")
        row = await db.get(AiCoverCatalogOverride, cover_id)
        deleted = row is not None and row.hidden
    if deleted:
        raise _cover_error(422, "AI_COVER_NOT_FOUND", "封面模板不存在或已删除，请重新选择")
    if row is not None:
        if not row.enabled:
            raise _cover_error(422, "AI_COVER_DISABLED", "该封面已禁用，请重新选择")
        if (is_custom_cover_id(cover_id) or row.prompt.strip()) and not _content_type_applies(
            list(row.content_type_names or []), content_type_name
        ):
            raise _cover_error(422, "AI_COVER_TYPE_MISMATCH", "该封面模板未关联当前内容类型，请重新选择")


async def validate_ai_cover_choice(
    db: AsyncSession, *, content_type_code: str = "", content_type_name: str = "", prompt_controls: dict
) -> None:
    explicit = str(prompt_controls.get("prompt_variant") or "").strip().lower()
    random_mode = prompt_controls.get("prompt_random", True)
    if not random_mode and explicit:
        await require_ai_cover_available(db, explicit, content_type_name=content_type_name)
        if is_custom_cover_id(explicit):
            return
    excluded = await unavailable_catalog_variants(db, content_type_name=content_type_name)
    pool = tuple(
        variant
        for variant in ai_cover_eligible_variants(
            content_type_code=content_type_code, content_type_name=content_type_name
        )
        if variant not in excluded
    )
    if not pool:
        raise _cover_error(422, "AI_COVER_UNAVAILABLE", "当前内容类型暂无可用 AI 封面")
    if not random_mode:
        try:
            resolve_ai_cover_variant(pool=pool, **prompt_controls)
        except ValueError as exc:
            raise _cover_error(422, "AI_COVER_UNAVAILABLE", "所选封面不可用，请重新选择") from exc


async def stored_cover_preview_bytes(db: AsyncSession, variant: str) -> tuple[bytes, str] | None:
    custom = await custom_cover_preview_bytes(db, variant)
    if custom:
        return custom
    cover_id = (variant or "").strip().lower()
    row = await db.get(AiCoverCatalogOverride, cover_id)
    if row is None or row.hidden or not row.image:
        return None
    return bytes(row.image), row.media_type or "image/png"


async def custom_cover_preview_bytes(db: AsyncSession, variant: str) -> tuple[bytes, str] | None:
    cover_id = (variant or "").strip().lower()
    if not is_custom_cover_id(cover_id):
        return None
    row = await db.get(AiCoverTemplate, cover_id)
    if row is None or not row.image:
        return None
    return bytes(row.image), row.media_type


async def selection_for_saved_cover(
    db: AsyncSession,
    variant: str | None,
    *,
    content_type_name: str = "",
    title: str = "",
    subtitle: str = "",
    form_values: dict | None = None,
) -> AiCoverJobSelection | None:
    cover_id = (variant or "").strip().lower()
    if not is_custom_cover_id(cover_id):
        return None
    row = await db.get(AiCoverTemplate, cover_id)
    if row is None:
        raise ValueError("封面模板不存在或已删除")
    await require_ai_cover_available(db, cover_id, content_type_name=content_type_name)
    return _with_live_copy(
        AiCoverJobSelection(prompt=row.prompt, variant=row.id, render_copy_with_image2=True),
        title=title,
        subtitle=subtitle,
        form_values=form_values,
    )


async def create_ai_cover_template(
    db: AsyncSession,
    user: User,
    *,
    name: str,
    prompt: str,
    content_type_names: list[str],
    file: UploadFile,
    enabled: bool = True,
    cover_kind: str = COVER_KIND_IMAGE_TEXT,
) -> dict:
    await ensure_cover_kind_columns(db)
    title = _clean_text(name, field="封面名称", limit=64)
    body = _clean_text(prompt, field="封面提示词", limit=_MAX_PROMPT_CHARS)
    kind = normalize_cover_kind(cover_kind)
    if kind == COVER_KIND_VIDEO:
        from yuxi.video.service import normalize_video_cover_prompt

        body = normalize_video_cover_prompt(body)
    names = _clean_content_types(content_type_names, required=kind != COVER_KIND_VIDEO)
    file_name = cover_upload_name(file.filename)
    image = await file.read()
    if not image:
        raise _cover_error(422, "AI_COVER_FILE_INVALID", "请上传封面模板图片")
    if len(image) > _MAX_IMAGE_BYTES:
        raise _cover_error(422, "AI_COVER_FILE_TOO_LARGE", "封面模板不能超过 10 MB")
    if kind != COVER_KIND_VIDEO:
        await ensure_default_content_types(db)
        await _require_known_content_types(db, names)
    await _require_unique_file_name(db, file_name)
    suffix = Path(file_name).suffix.lower()
    row = AiCoverTemplate(
        id=f"c{uuid.uuid4().hex[:16]}",
        name=title,
        prompt=body,
        cover_kind=kind,
        content_type_names=names,
        file_name=file_name,
        media_type=_ALLOWED_SUFFIXES[suffix],
        image=image,
        created_by=str(user.uid),
        enabled=enabled,
    )
    db.add(row)
    try:
        await db.flush()
    except IntegrityError as exc:
        raise _cover_error(409, "AI_COVER_DUPLICATE_FILE", "不可上传相同文件名称") from exc
    return {"cover": row.to_catalog_dict()}


def _clean_content_types(values: list[str], *, required: bool = True) -> list[str]:
    names: list[str] = []
    for value in values:
        text = value.strip()
        if text and text not in names:
            names.append(text)
    if required and not names:
        raise _cover_error(422, "AI_COVER_TYPE_REQUIRED", "请选择内容类型")
    return names


async def _require_known_content_types(db: AsyncSession, names: list[str]) -> None:
    result = await db.execute(select(ContentType.name).where(ContentType.name.in_(names)))
    known = {row[0] for row in result.all()}
    missing = [name for name in names if name not in known]
    if missing:
        raise _cover_error(422, "AI_COVER_TYPE_UNKNOWN", f"内容类型不存在：{'、'.join(missing)}")


async def _require_unique_file_name(
    db: AsyncSession,
    file_name: str,
    *,
    except_template_id: str | None = None,
    except_variant: str | None = None,
) -> None:
    template_query = select(AiCoverTemplate.id).where(func.lower(AiCoverTemplate.file_name) == file_name.lower())
    if except_template_id:
        template_query = template_query.where(AiCoverTemplate.id != except_template_id)
    if (await db.execute(template_query)).scalar_one_or_none():
        raise _cover_error(409, "AI_COVER_DUPLICATE_FILE", "不可上传相同文件名称")
    override_query = select(AiCoverCatalogOverride.variant).where(
        func.lower(AiCoverCatalogOverride.file_name) == file_name.lower()
    )
    if except_variant:
        override_query = override_query.where(AiCoverCatalogOverride.variant != except_variant)
    if (await db.execute(override_query)).scalar_one_or_none():
        raise _cover_error(409, "AI_COVER_DUPLICATE_FILE", "不可上传相同文件名称")


async def _read_replacement_image(
    db: AsyncSession,
    file: UploadFile | None,
    *,
    except_template_id: str | None = None,
    except_variant: str | None = None,
) -> tuple[str, str, bytes] | None:
    if file is None or not (file.filename or "").strip():
        return None
    file_name = cover_upload_name(file.filename)
    image = await file.read()
    if not image:
        raise _cover_error(422, "AI_COVER_FILE_INVALID", "请上传封面模板图片")
    if len(image) > _MAX_IMAGE_BYTES:
        raise _cover_error(422, "AI_COVER_FILE_TOO_LARGE", "封面模板不能超过 10 MB")
    await _require_unique_file_name(
        db,
        file_name,
        except_template_id=except_template_id,
        except_variant=except_variant,
    )
    suffix = Path(file_name).suffix.lower()
    return file_name, _ALLOWED_SUFFIXES[suffix], image


async def update_ai_cover_template(
    db: AsyncSession,
    cover_id: str,
    *,
    name: str,
    prompt: str,
    content_type_names: list[str],
    file: UploadFile | None = None,
    enabled: bool | None = None,
    cover_kind: str | None = None,
) -> dict:
    await ensure_cover_kind_columns(db)
    if (cover_id or "").strip().lower() == "smart-random" and enabled is not None:
        raise _cover_error(422, "AI_COVER_STATUS_UNSUPPORTED", "智能随机适配不支持启用或禁用")
    title = _clean_text(name, field="封面名称", limit=64)
    body = _clean_text(prompt, field="封面提示词", limit=_MAX_PROMPT_CHARS)
    cover_id = (cover_id or "").strip().lower()
    if is_custom_cover_id(cover_id):
        row = await db.get(AiCoverTemplate, cover_id)
        if row is None:
            raise _cover_error(404, "AI_COVER_NOT_FOUND", "封面不存在")
        kind = normalize_cover_kind(cover_kind if cover_kind is not None else row.cover_kind)
        if kind == COVER_KIND_VIDEO:
            from yuxi.video.service import normalize_video_cover_prompt

            body = normalize_video_cover_prompt(body)
        names = _clean_content_types(content_type_names, required=kind != COVER_KIND_VIDEO)
        if kind != COVER_KIND_VIDEO:
            await ensure_default_content_types(db)
            await _require_known_content_types(db, names)
        replacement = await _read_replacement_image(db, file, except_template_id=row.id)
        row.name = title
        row.prompt = body
        row.cover_kind = kind
        row.content_type_names = names
        if enabled is not None:
            row.enabled = enabled
        if replacement:
            row.file_name, row.media_type, row.image = replacement
        try:
            await db.flush()
        except IntegrityError as exc:
            raise _cover_error(409, "AI_COVER_DUPLICATE_FILE", "不可上传相同文件名称") from exc
        return {"cover": row.to_catalog_dict()}
    if cover_id not in catalog_cover_variants():
        raise _cover_error(404, "AI_COVER_NOT_FOUND", "封面不存在")
    kind = normalize_cover_kind(cover_kind)
    names = _clean_content_types(content_type_names, required=kind != COVER_KIND_VIDEO)
    if kind != COVER_KIND_VIDEO:
        await ensure_default_content_types(db)
        await _require_known_content_types(db, names)
    replacement = await _read_replacement_image(db, file, except_variant=cover_id)
    override = await db.get(AiCoverCatalogOverride, cover_id)
    if override is None:
        override = AiCoverCatalogOverride(
            variant=cover_id,
            name=title,
            prompt=body,
            cover_kind=kind,
            content_type_names=names,
        )
        db.add(override)
    override.name = title
    override.prompt = body
    override.cover_kind = kind
    override.content_type_names = names
    override.hidden = False
    if enabled is not None:
        override.enabled = enabled
    if replacement:
        override.file_name, override.media_type, override.image = replacement
    await db.flush()
    return {"cover": {"variant": cover_id, "cover_kind": kind}}


async def delete_ai_cover_template(db: AsyncSession, cover_id: str) -> dict:
    cover_id = (cover_id or "").strip().lower()
    if is_custom_cover_id(cover_id):
        row = await db.get(AiCoverTemplate, cover_id)
        if row is None:
            raise _cover_error(404, "AI_COVER_NOT_FOUND", "封面不存在")
        await db.delete(row)
        if cover_id == DOT_CENTER_COVER_ID:
            tombstone = await db.get(AiCoverCatalogOverride, cover_id)
            if tombstone is None:
                db.add(
                    AiCoverCatalogOverride(
                        variant=cover_id,
                        name=DOT_CENTER_COVER_NAME,
                        prompt="",
                        cover_kind=COVER_KIND_VIDEO,
                        content_type_names=[],
                        hidden=True,
                    )
                )
            else:
                tombstone.hidden = True
        await db.flush()
        return {"success": True}
    if cover_id not in catalog_cover_variants():
        raise _cover_error(404, "AI_COVER_NOT_FOUND", "封面不存在")
    override = await db.get(AiCoverCatalogOverride, cover_id)
    if override is None:
        override = AiCoverCatalogOverride(
            variant=cover_id,
            name=cover_id,
            prompt="",
            content_type_names=[],
            hidden=True,
        )
        db.add(override)
    else:
        override.hidden = True
    await db.flush()
    return {"success": True}


def _with_live_copy(
    selection: AiCoverJobSelection,
    *,
    title: str,
    subtitle: str,
    form_values: dict | None,
) -> AiCoverJobSelection:
    return AiCoverJobSelection(
        prompt=materialize_ai_cover_prompt(
            selection.prompt,
            title=title,
            subtitle=subtitle,
            form_values=form_values,
        ),
        variant=selection.variant,
        render_copy_with_image2=selection.render_copy_with_image2,
        extra_parameters=selection.extra_parameters,
    )


async def catalog_override_selection(
    db: AsyncSession,
    variant: str | None,
    *,
    content_type_name: str = "",
    title: str = "",
    subtitle: str = "",
    form_values: dict | None = None,
) -> AiCoverJobSelection | None:
    cover_id = (variant or "").strip().lower()
    if not cover_id or is_custom_cover_id(cover_id):
        return None
    row = await db.get(AiCoverCatalogOverride, cover_id)
    if row is None or row.hidden or not (row.prompt or "").strip():
        return None
    await require_ai_cover_available(db, cover_id, content_type_name=content_type_name)
    return _with_live_copy(
        AiCoverJobSelection(prompt=row.prompt, variant=row.variant, render_copy_with_image2=True),
        title=title,
        subtitle=subtitle,
        form_values=form_values,
    )


async def cover_generation_selection(
    db: AsyncSession,
    *,
    title: str,
    subtitle: str,
    form_values: dict | None,
    content_type_code: str,
    content_type_name: str,
    prompt_controls: dict,
) -> AiCoverJobSelection:
    await validate_ai_cover_choice(
        db, content_type_code=content_type_code, content_type_name=content_type_name, prompt_controls=prompt_controls
    )
    saved = await selection_for_saved_cover(
        db,
        prompt_controls.get("prompt_variant") if not prompt_controls.get("prompt_random", True) else None,
        content_type_name=content_type_name,
        title=title,
        subtitle=subtitle,
        form_values=form_values,
    )
    if saved:
        return saved
    selection = select_ai_cover_prompt(
        title=title,
        subtitle=subtitle,
        form_values=form_values,
        content_type_code=content_type_code,
        content_type_name=content_type_name,
        exclude_variants=await unavailable_catalog_variants(db, content_type_name=content_type_name),
        **prompt_controls,
    )
    override = await catalog_override_selection(
        db,
        selection.variant,
        content_type_name=content_type_name,
        title=title,
        subtitle=subtitle,
        form_values=form_values,
    )
    chosen = override or selection
    return _with_live_copy(chosen, title=title, subtitle=subtitle, form_values=form_values)
