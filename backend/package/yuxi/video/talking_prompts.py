"""口播提示词模板。后台可改，生成时按当次任务替换占位符。"""

from __future__ import annotations

import re
import uuid
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from yuxi.storage.minio.client import get_minio_client
from yuxi.storage.postgres.models_video import TalkingPrompt
from yuxi.utils.datetime_utils import utc_now_naive
from yuxi.video.service import AUDIO_BUCKET, browser_playback_url

PRESENCE_LIKENESS = "likeness"
PRESENCE_VOICEOVER = "voiceover"
PRESENCE_LABELS = {PRESENCE_LIKENESS: "有人物", PRESENCE_VOICEOVER: "没有人物"}
EXAMPLE_BUCKET = AUDIO_BUCKET
EXAMPLE_LIMIT = 80 * 1024 * 1024
TOKEN_RE = re.compile(r"\{([^{}]+)\}")

FIELD_TOKENS = {
    PRESENCE_LIKENESS: {
        "narration_prompt": {"时长", "讲解要求", "字数上限"},
        "script_prompt": {"时长", "旁白", "字数上限", "镜头时间"},
        "video_prompt": {"时长", "声线", "镜头对应", "分镜"},
    },
    PRESENCE_VOICEOVER: {
        "narration_prompt": {"时长", "讲解要求", "字数上限"},
        "script_prompt": {"时长", "旁白", "字数上限", "镜头时间"},
        "video_prompt": {"时长", "镜头对应", "分镜"},
    },
}
REQUIRED_TOKENS = {
    PRESENCE_LIKENESS: {
        "narration_prompt": {"时长", "讲解要求"},
        "script_prompt": {"时长", "旁白"},
        "video_prompt": {"时长", "声线", "镜头对应", "分镜"},
    },
    PRESENCE_VOICEOVER: {
        "narration_prompt": {"时长", "讲解要求"},
        "script_prompt": {"时长", "旁白"},
        "video_prompt": {"时长", "镜头对应", "分镜"},
    },
}

_NARRATION_RULE = (
    "直接对观众说。不要写图1、第一张、这张图片、参考图这类字，序号只用于排序。"
    "不要标题，不要分点，不要解释。"
    "开场直接介绍空间、风格或亮点，"
    "不要使用「推开这扇门」「推开门走进去」这类说法。"
)
_SCRIPT_RULE = "每个镜头单独成段，格式固定为三行：镜N｜约X秒、画面、台词。不要并成一整段口播稿。不要写图1、第一张、这张图片、参考图。"
LIKENESS_CLEAR_PATH_SCRIPT = "人物只在空地上站立或走动，绕开沙发、茶几、桌椅和柜子，不要坐下，不要从家具或墙里穿过去。"
LIKENESS_CLEAR_PATH_VIDEO = (
    "人物只走空地，绕开沙发、茶几、桌椅和柜子。"
    "身体不能穿过家具、墙面或台面。不要坐下，不要从沙发上走过。脚始终踩在地面上。"
)
LIKENESS_SPEECH_PACE_VIDEO = "讲解语速稍快、连贯，不要拖腔，不要把一句台词拆开慢慢说。"

SEED_NARRATION = {
    PRESENCE_LIKENESS: (
        "你写设计师探家口播，全文由同一个人亲口介绍房屋。"
        "第一句把观众带进这套房子，不要写成自我介绍。"
        "后面按空间各写一句，讲清空间、风格和亮点。不要写画外音。"
        f"{_NARRATION_RULE}"
        "时长约{时长}秒，不超过{字数上限}个字。讲解要求：{讲解要求}"
    ),
    PRESENCE_VOICEOVER: (
        "你写画外音旁白，全程以介绍房屋为主，不要写讲解人出镜。"
        "按空间各写一句，讲清空间、风格和亮点。"
        f"{_NARRATION_RULE}"
        "时长约{时长}秒，不超过{字数上限}个字。讲解要求：{讲解要求}"
    ),
}
SEED_SCRIPT = {
    PRESENCE_LIKENESS: (
        "你写设计师探家分镜。全片只有同一个出镜人，每一个镜头都由这个人在对应房屋空间里亲自讲解，"
        "不要画外音，不要没有人的空镜。"
        "人物自然站立、行走、转身或抬手介绍，并看向镜头。人物融入房间，不要用形象照原来的背景。"
        f"{LIKENESS_CLEAR_PATH_SCRIPT}"
        "镜1是这个人在第一个房屋空间里的开场，台词用一句话开始介绍这套房子，不要做自我介绍。"
        "从镜2起仍是同一个人在对应空间里讲解，画面写该空间、人物动作和镜头运动，台词继续介绍房屋。"
        f"{_SCRIPT_RULE}"
        "总时长{时长}秒。{镜头时间}全文不超过{字数上限}个字。旁白如下：\n{旁白}"
    ),
    PRESENCE_VOICEOVER: (
        "你写画外音分镜，没有出镜人。每个镜头对应一个房屋空间，"
        "画面写该空间、风格和镜头运动，台词是介绍房屋的画外音。"
        f"{_SCRIPT_RULE}"
        "总时长{时长}秒。{镜头时间}全文不超过{字数上限}个字。旁白如下：\n{旁白}"
    ),
}
SEED_VIDEO = {
    PRESENCE_LIKENESS: (
        "生成一条{时长}秒竖屏9:16的真实住宅设计师探家视频。\n"
        "严格使用参考图1中的人物作为全片唯一指定出镜人物。\n"
        "保持原人物五官、脸型、发型、服装和配饰高度一致，不使用图1原来的背景，全片不要换装、不要换脸。\n"
        "全片唯一出镜人物来自图1，所有镜头都由这个人亲自出镜讲解。\n"
        "{镜头对应}\n"
        "人物自然站立、行走、转身、抬手介绍空间，与镜头保持自然的眼神交流。\n"
        "人物真实融入室内环境，光影方向一致，身体比例自然，脚部与地面真实接触，不要抠图贴边。\n"
        f"{LIKENESS_CLEAR_PATH_VIDEO}\n"
        "全程使用同一位{声线}，普通话，语气专业、亲切、自然，有真实设计师讲解的感觉。\n"
        f"{LIKENESS_SPEECH_PACE_VIDEO}\n"
        "每一句台词均由画面中的人物亲口说出，嘴唇动作与中文台词精准同步，说完即停，不要另加一句。\n"
        "使用提供的住宅照片作为对应场景参考，严格保持原有室内装修、家具、空间布局、材质、木纹、灯光及软装陈设，不要改成另一套风格。\n"
        "采用专业稳定器跟拍，人物中景为主，结合缓慢推进、横向移动和跟随运镜。保持真实家装纪录片摄影质感。\n"
        "禁止人物换脸、服装变化、声线变化、额外人物、画外旁白、纯空间空镜、嘴型不同步、"
        "人物穿模、身体穿过家具、家具变形、空间结构改变、手指异常和镜头剧烈晃动、字幕和水印。\n"
        "{分镜}"
    ),
    PRESENCE_VOICEOVER: (
        "生成一段{时长}秒高端住宅室内设计作品展示视频，9:16竖屏，电影级写实摄影。\n"
        "空间、风格、色彩和材质以参考图和下面的分镜为准，不要改成另一套风格。\n"
        "严格按照上传的参考图片生成视频，保持原有户型结构、空间比例、墙面造型、家具位置、装饰摆件、灯光及材质不变。\n"
        "{镜头对应}\n"
        "画面中不要出现讲解人，台词用画外音按镜头念完，说完即停，不要另加一句。\n"
        "摄影机采用专业稳定器运镜，缓慢推进、平稳横移、自然景深变化。镜头运动轻柔舒缓，突出空间纵深感和设计细节。\n"
        "旁白使用温和沉稳、有亲和力的声音，像室内设计师自然讲述。背景音乐采用轻柔古琴与钢琴，音量低于人声。\n"
        "禁止空间扭曲、家具变形、墙体移动、物品凭空出现、镜头剧烈晃动、快速旋转、过度曝光、卡通感、虚假渲染感、乱码文字、字幕及水印。\n"
        "{分镜}"
    ),
}
SEEDS = (
    {
        "id": "talking_prompt_likeness",
        "presence": PRESENCE_LIKENESS,
        "name": "设计师探家",
        "sort_order": 1,
    },
    {
        "id": "talking_prompt_voiceover",
        "presence": PRESENCE_VOICEOVER,
        "name": "住宅展示画外音",
        "sort_order": 2,
    },
)


def prompt_tokens(text: str) -> list[str]:
    return [item.strip() for item in TOKEN_RE.findall(text or "")]


def validate_talking_prompt(*, presence: str, narration_prompt: str, script_prompt: str, video_prompt: str) -> None:
    if presence not in PRESENCE_LABELS:
        raise HTTPException(status_code=400, detail="请选择有人物或没有人物")
    fields = {
        "narration_prompt": narration_prompt,
        "script_prompt": script_prompt,
        "video_prompt": video_prompt,
    }
    labels = {"narration_prompt": "旁白提示词", "script_prompt": "分镜提示词", "video_prompt": "视频提示词"}
    for key, text in fields.items():
        if not str(text or "").strip():
            raise HTTPException(status_code=400, detail=f"请填写{labels[key]}")
        found = set(prompt_tokens(text))
        allowed = FIELD_TOKENS[presence][key]
        unknown = sorted(found - allowed)
        if unknown:
            raise HTTPException(status_code=400, detail=f"{labels[key]}不能使用占位符{{{unknown[0]}}}")
        missing = sorted(REQUIRED_TOKENS[presence][key] - found)
        if missing:
            raise HTTPException(status_code=400, detail=f"{labels[key]}需要保留占位符{{{missing[0]}}}")


def render_talking_prompt(template: str, values: dict[str, str]) -> str:
    def replace(match: re.Match[str]) -> str:
        key = match.group(1).strip()
        if key not in values:
            raise ValueError(f"无法替换占位符{{{key}}}")
        return str(values[key])

    return TOKEN_RE.sub(replace, template or "").strip()


def shot_mapping(case_count: int, *, use_likeness: bool) -> str:
    if case_count < 1:
        raise ValueError("请选择案例图")
    if use_likeness:
        if case_count == 1:
            return "镜1用图1的人物在图2的空间里开场，镜2仍是这个人在图2的空间里讲解"
        return "镜1用图1的人物在图2的空间里开场，镜2起每个镜头都是这个人按案例图顺序在对应空间里讲解"
    if case_count == 1:
        return "镜1对应图1"
    return "镜1对应图1，之后每个镜头按顺序对应下一张案例图"


def _new_id() -> str:
    return f"tprompt_{uuid.uuid4().hex[:16]}"


async def ensure_talking_prompts(db: AsyncSession) -> None:
    await db.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS talking_prompts (
                id VARCHAR(64) PRIMARY KEY,
                presence VARCHAR(32) NOT NULL,
                name VARCHAR(80) NOT NULL,
                narration_prompt TEXT NOT NULL DEFAULT '',
                script_prompt TEXT NOT NULL DEFAULT '',
                video_prompt TEXT NOT NULL DEFAULT '',
                example_bucket VARCHAR(120) NOT NULL DEFAULT '',
                example_object TEXT NOT NULL DEFAULT '',
                enabled BOOLEAN NOT NULL DEFAULT TRUE,
                sort_order INTEGER NOT NULL DEFAULT 0,
                created_at TIMESTAMP,
                updated_at TIMESTAMP
            )
            """
        )
    )
    for seed in SEEDS:
        found = (
            await db.execute(select(TalkingPrompt.id).where(TalkingPrompt.presence == seed["presence"]).limit(1))
        ).first()
        if found is not None:
            continue
        presence = seed["presence"]
        db.add(
            TalkingPrompt(
                id=seed["id"],
                presence=presence,
                name=seed["name"],
                narration_prompt=SEED_NARRATION[presence],
                script_prompt=SEED_SCRIPT[presence],
                video_prompt=SEED_VIDEO[presence],
                example_bucket="",
                example_object="",
                enabled=True,
                sort_order=seed["sort_order"],
            )
        )
    opening_rule = "开场直接介绍空间、风格或亮点，不要使用「推开这扇门」「推开门走进去」这类说法。"
    rows = (await db.execute(select(TalkingPrompt))).scalars().all()
    for row in rows:
        prompt = row.narration_prompt or ""
        if opening_rule not in prompt:
            row.narration_prompt = f"{prompt.rstrip()}{opening_rule}"
        if row.presence != PRESENCE_LIKENESS:
            continue
        script = row.script_prompt or ""
        if LIKENESS_CLEAR_PATH_SCRIPT not in script:
            row.script_prompt = f"{script.rstrip()}{LIKENESS_CLEAR_PATH_SCRIPT}"
        video = row.video_prompt or ""
        if LIKENESS_CLEAR_PATH_VIDEO not in video:
            row.video_prompt = f"{video.rstrip()}\n{LIKENESS_CLEAR_PATH_VIDEO}"
            video = row.video_prompt
        if LIKENESS_SPEECH_PACE_VIDEO not in video:
            row.video_prompt = f"{video.rstrip()}\n{LIKENESS_SPEECH_PACE_VIDEO}"
    await db.flush()


def _with_preview(row: TalkingPrompt) -> dict[str, Any]:
    item = row.to_dict()
    item["preview_url"] = ""
    if (row.example_bucket or "").strip() and (row.example_object or "").strip():
        try:
            item["preview_url"] = browser_playback_url(row.example_bucket, row.example_object)
        except Exception:
            item["preview_url"] = ""
    return item


async def list_talking_prompts(db: AsyncSession) -> list[dict[str, Any]]:
    await ensure_talking_prompts(db)
    rows = (
        (await db.execute(select(TalkingPrompt).order_by(TalkingPrompt.sort_order, TalkingPrompt.created_at)))
        .scalars()
        .all()
    )
    return [_with_preview(row) for row in rows]


async def active_talking_prompt(db: AsyncSession, *, use_likeness: bool) -> TalkingPrompt:
    await ensure_talking_prompts(db)
    presence = PRESENCE_LIKENESS if use_likeness else PRESENCE_VOICEOVER
    row = (
        (
            await db.execute(
                select(TalkingPrompt)
                .where(TalkingPrompt.presence == presence, TalkingPrompt.enabled.is_(True))
                .order_by(TalkingPrompt.sort_order, TalkingPrompt.created_at)
                .limit(1)
            )
        )
        .scalars()
        .first()
    )
    if row is None:
        label = PRESENCE_LABELS[presence]
        raise HTTPException(status_code=400, detail=f"请先在视频配置启用一条{label}的口播提示词")
    return row


def _clean_name(value: object) -> str:
    name = str(value or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="请填写提示词名称")
    if len(name) > 80:
        raise HTTPException(status_code=400, detail="提示词名称不能超过 80 字")
    return name


async def save_talking_prompt(
    db: AsyncSession, payload: dict[str, Any], prompt_id: str | None = None
) -> dict[str, Any]:
    await ensure_talking_prompts(db)
    row = await db.get(TalkingPrompt, prompt_id) if prompt_id else None
    if prompt_id and row is None:
        raise HTTPException(status_code=404, detail="口播提示词不存在")
    presence = str(payload.get("presence") or (row.presence if row else "")).strip()
    narration_prompt = str(
        payload.get("narration_prompt") if "narration_prompt" in payload else (row.narration_prompt if row else "")
    )
    script_prompt = str(
        payload.get("script_prompt") if "script_prompt" in payload else (row.script_prompt if row else "")
    )
    video_prompt = str(payload.get("video_prompt") if "video_prompt" in payload else (row.video_prompt if row else ""))
    validate_talking_prompt(
        presence=presence,
        narration_prompt=narration_prompt,
        script_prompt=script_prompt,
        video_prompt=video_prompt,
    )
    if row is None:
        row = TalkingPrompt(id=_new_id(), example_bucket="", example_object="")
        db.add(row)
    row.presence = presence
    row.name = _clean_name(payload.get("name") if "name" in payload else row.name)
    row.narration_prompt = narration_prompt.strip()
    row.script_prompt = script_prompt.strip()
    row.video_prompt = video_prompt.strip()
    if "enabled" in payload:
        row.enabled = bool(payload.get("enabled"))
    elif not prompt_id:
        row.enabled = True
    try:
        row.sort_order = int(
            payload.get("sort_order") if payload.get("sort_order") is not None else row.sort_order or 0
        )
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="排序需要是数字") from exc
    row.updated_at = utc_now_naive()
    await db.flush()
    return _with_preview(row)


async def delete_talking_prompt(db: AsyncSession, prompt_id: str) -> None:
    row = await db.get(TalkingPrompt, prompt_id)
    if row is None:
        raise HTTPException(status_code=404, detail="口播提示词不存在")
    if (row.example_object or "").strip():
        await get_minio_client().adelete_file(row.example_bucket, row.example_object)
    await db.delete(row)
    await db.flush()


async def upload_talking_example(
    db: AsyncSession, prompt_id: str, *, data: bytes, filename: str, content_type: str
) -> dict[str, Any]:
    row = await db.get(TalkingPrompt, prompt_id)
    if row is None:
        raise HTTPException(status_code=404, detail="口播提示词不存在")
    if not data:
        raise HTTPException(status_code=400, detail="请上传案例视频")
    if len(data) > EXAMPLE_LIMIT:
        raise HTTPException(status_code=400, detail="案例视频不能超过 80MB")
    suffix = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if suffix not in {"mp4", "webm", "mov"}:
        raise HTTPException(status_code=400, detail="案例视频请使用 mp4、webm 或 mov")
    media = content_type if content_type.startswith("video/") else "video/mp4"
    object_name = f"talking-prompt-examples/{uuid.uuid4().hex}.{suffix}"
    client = get_minio_client()
    await client.aupload_file(EXAMPLE_BUCKET, object_name, data, media)
    if (row.example_object or "").strip():
        await client.adelete_file(row.example_bucket or EXAMPLE_BUCKET, row.example_object)
    row.example_bucket = EXAMPLE_BUCKET
    row.example_object = object_name
    row.updated_at = utc_now_naive()
    await db.flush()
    return _with_preview(row)
