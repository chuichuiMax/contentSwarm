"""口播视频：识图、旁白、脚本，再按参考图提交万相。"""

from __future__ import annotations

import asyncio
import os
import re

from fastapi import HTTPException
from langchain_core.messages import HumanMessage, SystemMessage
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from yuxi.agents import load_chat_model, resolve_chat_model_spec
from yuxi.image_design.analysis import configured_image_design_vision_model_spec
from yuxi.storage.minio.client import get_minio_client
from yuxi.storage.postgres.models_video import (
    VideoJob,
    VideoModel,
    VideoOption,
    VideoPointAccount,
    VideoPointLedger,
    VideoTag,
    VideoTagCombo,
)
from yuxi.utils import logger
from yuxi.utils.datetime_utils import utc_now_naive
from yuxi.video.pricing import quote_video_points
from yuxi.video.service import (
    COMPANY_OWNER,
    SOURCE_VIDEO,
    _account,
    _load_video_images,
    _new_id,
    _pick_option,
    _setting,
    ensure_cover_backend_for_model,
    ensure_video_defaults,
    match_combo_name,
    require_subtitle_style_enabled,
    require_subtitle_switch,
)
from yuxi.video.subtitles import _jpeg_data_url, _response_text, subtitle_char_count, subtitle_style
from yuxi.video.talking_prompts import active_talking_prompt, render_talking_prompt, shot_mapping

TALKING_ASPECT = "9:16"
SCRIPT_CHAR_LIMIT = 1800
MAX_TALKING_CASES = 6
TALKING_SECONDS_PER_IMAGE = 4
WAN_REFERENCE_IMAGE_MAX = 10
HAPPYWAN_REFERENCE_IMAGE_MAX = 50
CHAT_TIMEOUT_SECONDS = 180
CHAT_TIMEOUT_ATTEMPTS = 2


def talking_script_limit(seconds: int, shot_count: int = 1) -> int:
    """分镜脚本全文上限 1800 字。"""
    del seconds, shot_count
    return SCRIPT_CHAR_LIMIT


OWN_VOICE_CHARS_PER_SECOND = 4


async def own_voice_requested(db: AsyncSession, payload: dict) -> bool:
    if not payload.get("use_own_voice"):
        return False
    setting = await _setting(db)
    if not bool(getattr(setting, "own_voice_enabled", True)):
        raise HTTPException(status_code=400, detail="本人声音未开启")
    return True


def talking_max_cases_for_durations(seconds: list[int], *, model_name: str = "") -> int:
    """口播按最长时长每张 4 秒计算可选案例图，且不超过模型一次能收的参考图。"""
    longest = max((int(item) for item in seconds), default=0)
    limit = max(1, longest // TALKING_SECONDS_PER_IMAGE) if longest else MAX_TALKING_CASES
    if model_name:
        limit = min(limit, model_reference_image_max(model_name))
    return limit


def model_reference_image_max(model_name: str) -> int:
    from yuxi.video.own_voice import is_happywan_model

    return HAPPYWAN_REFERENCE_IMAGE_MAX if is_happywan_model(model_name) else WAN_REFERENCE_IMAGE_MAX


def require_model_reference_images(model_name: str, image_count: int) -> None:
    maximum = model_reference_image_max(model_name)
    if int(image_count) > maximum:
        raise HTTPException(status_code=400, detail=f"当前模型一次最多接收 {maximum} 张参考图")


async def talking_case_limit(db: AsyncSession) -> int:
    await ensure_video_defaults(db)
    rows = (await db.execute(select(VideoOption).where(VideoOption.group_code == "duration"))).scalars().all()
    seconds = []
    for row in rows:
        if not row.enabled:
            continue
        try:
            seconds.append(int(str(row.value)))
        except (TypeError, ValueError):
            continue
    model = (
        (
            await db.execute(
                select(VideoModel).where(VideoModel.enabled.is_(True)).order_by(VideoModel.sort_order).limit(1)
            )
        )
        .scalars()
        .first()
    )
    return talking_max_cases_for_durations(seconds, model_name=str(getattr(model, "model_name", "") or ""))


def talking_narration_limit(seconds: int, *, own_voice: bool = False) -> int:
    """旁白比口播稿宽松，留给后面收成脚本。本人声音按可朗读时长收紧。"""
    seconds = int(seconds)
    if not own_voice:
        return seconds * 8
    speakable = max(2, seconds - 2)
    return speakable * OWN_VOICE_CHARS_PER_SECOND


def require_own_voice_text_limit(text: str, seconds: int) -> None:
    """本人声音克隆配音必须落在可朗读字数内。"""
    limit = talking_narration_limit(seconds, own_voice=True)
    if subtitle_char_count(text) > limit:
        raise HTTPException(
            status_code=400,
            detail=f"本人声音旁白不能超过 {limit} 个字，请缩短后再生成",
        )


PORTRAIT_VOICES = (
    "少年女性",
    "少年男性",
    "青年女性",
    "青年男性",
    "中年女性",
    "中年男性",
    "老年女性",
    "老年男性",
)


def portrait_voice_label(raw: str) -> str:
    line = (raw or "").strip().splitlines()[0] if (raw or "").strip() else ""
    line = line.strip("。．.「」\"' ")
    for label in PORTRAIT_VOICES:
        if label in line:
            return label
    raise ValueError("无法根据形象照判断配音")


def _render(template: str, values: dict[str, str]) -> str:
    try:
        return render_talking_prompt(template, values)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def talking_style_text(tags: list[dict]) -> str:
    lines: list[str] = []
    for item in tags:
        sentence = str((item or {}).get("prompt_text") or "").strip()
        if sentence and sentence not in lines:
            lines.append(sentence)
    return "\n".join(lines)


def talking_style_script_rule(style_text: str) -> str:
    text = str(style_text or "").strip()
    if not text:
        return ""
    return (
        "每一镜的画面按下面风格写运镜、节奏、光影和氛围，台词仍只介绍房屋。"
        f"人物绕开家具，不要穿模。单镜里不要切得太碎，结尾仍要停住。\n{text}"
    )


def with_talking_style_prompt(prompt: str, style_text: str) -> str:
    text = str(prompt or "").rstrip()
    style = str(style_text or "").strip()
    if not style:
        return text
    extra = (
        "全片画面按下面风格拍摄，运镜、节奏、光影和氛围以这里为准；"
        "空间、材质和家具仍以参考图为准。人物绕开家具，身体不能穿过沙发、茶几或墙。"
        "单镜不要切得太碎，结尾放慢并停住。\n"
        f"{style}"
    )
    return f"{text}\n{extra}" if text else extra


async def resolve_talking_style(db: AsyncSession, tag_ids: object) -> dict:
    ids = [str(item).strip() for item in (tag_ids or []) if str(item).strip()]
    if not ids:
        return {"tag_ids": [], "combo_id": "", "combo_name": "", "style_text": "", "tags": []}
    await ensure_video_defaults(db)
    rows = (await db.execute(select(VideoTag).where(VideoTag.enabled.is_(True)))).scalars().all()
    tag_map = {tag.id: tag for tag in rows if tag.group_code != "audio"}
    tags = []
    for tag_id in ids:
        tag = tag_map.get(tag_id)
        if tag is None:
            raise HTTPException(status_code=400, detail="画面标签不存在或未启用")
        tags.append(
            {
                "id": tag.id,
                "group_code": tag.group_code,
                "name": tag.name,
                "prompt_text": tag.prompt_text or "",
            }
        )
    combos = (await db.execute(select(VideoTagCombo).where(VideoTagCombo.enabled.is_(True)))).scalars().all()
    combo_name = match_combo_name(list(combos), ids)
    combo_id = next((combo.id for combo in combos if combo.name == combo_name), "")
    return {
        "tag_ids": ids,
        "combo_id": combo_id,
        "combo_name": combo_name,
        "style_text": talking_style_text(tags),
        "tags": tags,
    }


def ending_hold_text(seconds: int) -> str:
    """成片在结尾留停顿，避免台词和动作在最后一帧被切断。"""
    del seconds
    return "最后约2秒不要再说新台词，前面的话要在这之前说完。结尾把镜头放慢并停住，动作收住，不要在说话或迈步中途切断。"


def script_timing(seconds: int, room_count: int, *, use_likeness: bool) -> str:
    opening = 3 if use_likeness else 0
    spoken = max(opening + room_count, seconds - 2)
    per_shot = max(1, (spoken - opening) // room_count)
    body = (
        f"镜1约{opening}秒，是这个人在第一个空间里的开场。后面{room_count}个镜头仍由同一个人在对应房间里讲解，每镜约{per_shot}秒。"
        if use_likeness
        else f"共{room_count}个镜头，都用来介绍房屋，每镜约{per_shot}秒。"
    )
    hold = ending_hold_text(seconds)
    return f"{body}{hold}" if hold else body


async def _duration_seconds(db: AsyncSession, value: object) -> int:
    """时长与自由创作一致，读取视频配置里的 duration 选项。"""
    await ensure_video_defaults(db)
    options = (await db.execute(select(VideoOption).where(VideoOption.group_code == "duration"))).scalars().all()
    text = str(value or "").strip()
    picked = _pick_option(list(options), "duration", text or None)
    try:
        return int(str(picked.value))
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="时长配置无效") from exc


_ROOM_NAMES = (
    "客餐厅",
    "儿童房",
    "衣帽间",
    "卫生间",
    "洗手间",
    "多功能房",
    "主卧",
    "次卧",
    "老人房",
    "客厅",
    "餐厅",
    "厨房",
    "卧室",
    "书房",
    "阳台",
    "玄关",
    "浴室",
    "茶室",
    "车库",
    "楼梯",
    "过道",
)


def _clean_space_name(value: str) -> str:
    name = re.split(r"[，。,.、；;]", (value or "").strip())[0]
    name = re.sub(r"[（(].*?[）)]", "", name).strip(" 。．.「」\"'")
    if name.endswith("空间") and len(name) > 2:
        name = name[:-2].strip()
    return name[:8]


def space_label(text: str) -> str:
    """从识图结果里取出空间名。优先读「空间名：」，再读「空间：」，最后从正文里找房间词。"""
    body = (text or "").replace("\r\n", "\n")
    named = re.search(r"空间名\s*[:：]\s*(\S+)", body)
    if named:
        cleaned = _clean_space_name(named.group(1))
        if cleaned:
            return cleaned
    for line in body.splitlines():
        match = re.search(r"空间\s*[:：]\s*(\S+)", line)
        if match is None:
            continue
        cleaned = _clean_space_name(match.group(1))
        if cleaned:
            return cleaned
    for room in _ROOM_NAMES:
        if room in body:
            return room
    raw = body.strip()
    if raw and "\n" not in raw and not raw.startswith("空间"):
        return raw[:8]
    return ""


def shot_weights(script: str, count: int) -> list[float]:
    weights: list[float] = []
    for part in re.split(r"(?=镜\s*\d+)", script or ""):
        block = part.strip()
        if not re.match(r"镜\s*\d+", block):
            continue
        match = re.search(r"约\s*(\d+(?:\.\d+)?)\s*秒", block)
        seconds = float(match.group(1)) if match else 1.0
        weights.append(seconds if seconds > 0 else 1.0)
        if len(weights) == count:
            break
    if len(weights) < count:
        weights.extend([1.0] * (count - len(weights)))
    return weights[:count]


def storyboard_subtitle_cues(script: str) -> list[tuple[str, float]]:
    """从分镜里取出每镜台词，并用「约X秒」作为压字幕的时间权重。"""
    text = (script or "").replace("\r\n", "\n").replace("\r", "\n")
    parts = re.split(r"(?=镜\s*\d+)", text)
    cues: list[tuple[str, float]] = []
    for part in parts:
        block = part.strip()
        if not block:
            continue
        line_match = re.search(r"台词\s*[:：]\s*(.+)", block)
        if line_match is None:
            continue
        line = line_match.group(1).strip()
        if not line:
            continue
        duration_match = re.search(r"约\s*(\d+(?:\.\d+)?)\s*秒", block)
        seconds = float(duration_match.group(1)) if duration_match else 1.0
        cues.append((line, seconds if seconds > 0 else 1.0))
    return cues


def merge_same_space_cues(lines: list[str], weights: list[float]) -> tuple[list[str], list[float]]:
    """相邻镜头空间名相同则合成一句，时间加在一起。"""
    merged_lines: list[str] = []
    merged_weights: list[float] = []
    for line, weight in zip(lines, weights, strict=True):
        if merged_lines and merged_lines[-1] == line:
            merged_weights[-1] += weight
            continue
        merged_lines.append(line)
        merged_weights.append(weight)
    return merged_lines, merged_weights


SPACE_SUBTITLE_SKIP_REASON = "有案例图没有识别出空间，未加字幕"


def _talking_subtitle(
    script: str,
    spaces: list[str],
    *,
    use_likeness: bool,
    enabled: bool,
) -> dict:
    if not enabled:
        return {"enabled": False, "text": "", "lines": []}
    names = [space_label(item) for item in spaces]
    if not names or any(not item for item in names):
        logger.warning("talking space subtitle skipped: %s", SPACE_SUBTITLE_SKIP_REASON)
        return {
            "enabled": False,
            "requested": True,
            "skip_reason": SPACE_SUBTITLE_SKIP_REASON,
            "text": "",
            "lines": [],
        }
    lines = [names[0], *names] if use_likeness else names
    lines, weights = merge_same_space_cues(lines, shot_weights(script, len(lines)))
    style = subtitle_style("dot-center")
    return {
        "enabled": True,
        "text": " / ".join(f"· {line} ·" for line in lines),
        "lines": lines,
        "weights": weights,
        "style": style,
    }


def _requirements(value: object) -> str:
    text = str(value or "").strip()
    if len(text) > 500:
        raise HTTPException(status_code=400, detail="讲解要求不能超过 500 字")
    return text


async def _clarity(db: AsyncSession, value: object) -> str:
    await ensure_video_defaults(db)
    options = (await db.execute(select(VideoOption).where(VideoOption.group_code == "clarity"))).scalars().all()
    text = str(value or "").strip()
    return _pick_option(list(options), "clarity", text or None).value


async def _enabled_model(db: AsyncSession, clarity: str) -> VideoModel:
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
        raise HTTPException(status_code=400, detail="请先启用一个视频模型")
    if not model.connection_ready:
        missing = "密钥或网关地址" if (model.provider or "") == "keenlight" else "密钥或业务空间"
        raise HTTPException(status_code=400, detail=f"视频模型还没有配置{missing}")
    if model.resolved_point_rates.get(clarity) is None:
        raise HTTPException(status_code=400, detail=f"{clarity} 没有每秒积分")
    return model


async def _vision_text(blob: bytes) -> str:
    try:
        model = load_chat_model(
            fully_specified_name=configured_image_design_vision_model_spec(),
            temperature=0,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail="识图模型不可用，请稍后重试") from exc
    try:
        image_url = _jpeg_data_url(blob)
    except Exception as exc:
        raise HTTPException(status_code=400, detail="案例图无法读取") from exc
    timeout = float(os.getenv("IMAGE_DESIGN_VISION_TIMEOUT_SECONDS", "50"))
    try:
        response = await asyncio.wait_for(
            model.ainvoke(
                [
                    SystemMessage(content="你只根据这一张家装案例图写四行，不要解释。"),
                    HumanMessage(
                        content=[
                            {
                                "type": "text",
                                "text": (
                                    "空间名：只写一个短词，例如客厅、主卧、客餐厅，不要标点。\n"
                                    "空间：用一句话说明这是什么空间\n"
                                    "风格：什么风格\n"
                                    "亮点：画面里最出彩的一点\n"
                                    "每行一句，第一行必须是空间名。"
                                ),
                            },
                            {"type": "image_url", "image_url": {"url": image_url}},
                        ]
                    ),
                ]
            ),
            timeout=timeout,
        )
    except TimeoutError as exc:
        raise HTTPException(status_code=400, detail="识图超时，请稍后重试") from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail="识图失败，请稍后重试") from exc
    text = _response_text(response).strip()
    if not text:
        raise HTTPException(status_code=400, detail="这张案例图没有识别出内容")
    return text


async def describe_portrait_voice(blob: bytes) -> str:
    try:
        model = load_chat_model(
            fully_specified_name=configured_image_design_vision_model_spec(),
            temperature=0,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail="识图模型不可用，请稍后重试") from exc
    try:
        image_url = _jpeg_data_url(blob)
    except Exception as exc:
        raise HTTPException(status_code=400, detail="形象照无法读取") from exc
    timeout = float(os.getenv("IMAGE_DESIGN_VISION_TIMEOUT_SECONDS", "50"))
    choices = "、".join(PORTRAIT_VOICES)
    try:
        response = await asyncio.wait_for(
            model.ainvoke(
                [
                    SystemMessage(content=f"只根据这张人物照片判断配音。只输出其中一个：{choices}。不要解释。"),
                    HumanMessage(content=[{"type": "image_url", "image_url": {"url": image_url}}]),
                ]
            ),
            timeout=timeout,
        )
    except TimeoutError as exc:
        raise HTTPException(status_code=400, detail="形象照识别超时，请稍后重试") from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail="形象照识别失败，请稍后重试") from exc
    try:
        return portrait_voice_label(_response_text(response))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="无法根据形象照判断配音，请换一张正脸照") from exc


async def _chat_text(system: str, user: str) -> str:
    try:
        model = load_chat_model(fully_specified_name=resolve_chat_model_spec(None), temperature=0.4)
    except Exception as exc:
        raise HTTPException(status_code=400, detail="对话模型不可用，请稍后重试") from exc
    last_timeout: TimeoutError | None = None
    for attempt in range(CHAT_TIMEOUT_ATTEMPTS):
        try:
            response = await asyncio.wait_for(
                model.ainvoke([SystemMessage(content=system), HumanMessage(content=user)]),
                timeout=CHAT_TIMEOUT_SECONDS,
            )
        except TimeoutError as exc:
            last_timeout = exc
            if attempt + 1 < CHAT_TIMEOUT_ATTEMPTS:
                logger.warning("talking chat timed out after %ss, retrying", CHAT_TIMEOUT_SECONDS)
                continue
            raise HTTPException(status_code=400, detail="生成超时，请稍后重试") from exc
        except Exception as exc:
            raise HTTPException(status_code=400, detail="生成失败，请稍后重试") from exc
        text = _response_text(response).strip()
        if not text:
            raise HTTPException(status_code=400, detail="没有生成文字，请重试")
        return text
    raise HTTPException(status_code=400, detail="生成超时，请稍后重试") from last_timeout


async def _case_images(db: AsyncSession, *, owner_uid: str, image_ids: list[str]) -> list[dict]:
    ids = [str(item).strip() for item in image_ids if str(item).strip()]
    maximum = await talking_case_limit(db)
    if not 1 <= len(ids) <= maximum:
        raise HTTPException(status_code=400, detail=f"请选择 1 到 {maximum} 张案例图")
    if len(ids) != len(set(ids)):
        raise HTTPException(status_code=400, detail="案例图不能重复")
    return await _load_video_images(db, owner_uid=owner_uid, image_ids=ids, roles={item: "reference" for item in ids})


async def create_narration(db: AsyncSession, *, owner_uid: str, payload: dict) -> dict:
    seconds = await _duration_seconds(db, payload.get("duration"))
    requirements = _requirements(payload.get("requirements"))
    images = await _case_images(db, owner_uid=owner_uid, image_ids=list(payload.get("image_ids") or []))
    storage = get_minio_client()
    blobs = [await storage.adownload_file(image["bucket_name"], image["object_name"]) for image in images]
    observations = list(await asyncio.gather(*[_vision_text(blob) for blob in blobs]))
    spaces = [{"id": image["id"], "name": space_label(text)} for image, text in zip(images, observations, strict=True)]
    numbered = "\n\n".join(f"素材{index + 1}\n{text}" for index, text in enumerate(observations))
    ask = requirements or "按案例本身讲解，语气自然。"
    use_likeness = bool(payload.get("use_likeness"))
    own_voice = await own_voice_requested(db, payload)
    limit = talking_narration_limit(seconds, own_voice=own_voice)
    template = await active_talking_prompt(db, use_likeness=use_likeness)
    own_voice_rule = (
        f"这是本人声音配音，全文必须不超过{limit}个字。每句写成完整的话，不要拆成几个字，不要展开描写。\n"
        if own_voice
        else ""
    )
    narration = await _chat_text(
        _render(
            template.narration_prompt,
            {
                "时长": str(seconds),
                "讲解要求": ask,
                "字数上限": str(limit),
            },
        ),
        own_voice_rule
        + (f"{ending_hold_text(seconds)}\n" if ending_hold_text(seconds) else "")
        + "开场直接介绍空间、风格或亮点，不要使用「推开这扇门」「推开门走进去」这类说法。\n"
        + f"下面按顺序给出房屋识图结果，序号不要写进旁白。\n\n{numbered}",
    )
    if own_voice and subtitle_char_count(narration) > limit:
        narration = await _chat_text(
            f"把旁白压缩到不超过{limit}个字。保留空间和亮点，不要标题，不要解释。",
            narration,
        )
    if own_voice:
        require_own_voice_text_limit(narration, seconds)
    return {
        "observations": observations,
        "spaces": spaces,
        "narration": narration,
        "narration_limit": limit,
        "script_limit": talking_script_limit(seconds, len(images)),
    }


async def _shot_count(db: AsyncSession, value: object) -> int:
    try:
        count = int(str(value))
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="请按案例图数量生成分镜") from exc
    maximum = await talking_case_limit(db)
    if not 1 <= count <= maximum:
        raise HTTPException(status_code=400, detail=f"分镜数量需在 1 到 {maximum} 个")
    return count


async def create_script(db: AsyncSession, payload: dict) -> dict:
    seconds = await _duration_seconds(db, payload.get("duration"))
    narration = str(payload.get("narration") or "").strip()
    if not narration:
        raise HTTPException(status_code=400, detail="请先生成或填写旁白")
    room_count = await _shot_count(db, payload.get("image_count"))
    use_likeness = bool(payload.get("use_likeness"))
    shot_count = room_count + (1 if use_likeness else 0)
    limit = talking_script_limit(seconds, shot_count)
    timing = script_timing(seconds, room_count, use_likeness=use_likeness)
    template = await active_talking_prompt(db, use_likeness=use_likeness)
    ask = "按提示词写分镜，保留旁白里的空间和风格，去掉提到图片顺序的话。"
    style = await resolve_talking_style(db, payload.get("tag_ids"))
    style_rule = talking_style_script_rule(style["style_text"])
    if style_rule:
        ask += "\n" + style_rule
    if await own_voice_requested(db, payload):
        spoken_limit = talking_narration_limit(seconds, own_voice=True)
        require_own_voice_text_limit(narration, seconds)
        ask += (
            "本人声音要把台词念完。每镜台词写成一句完整的话，按该镜时长自然说完，不要拆成几个字，"
            f"不要把旁白扩写成更长的讲解。全部台词合计不超过{spoken_limit}个字。"
        )
    script = await _chat_text(
        _render(
            template.script_prompt,
            {
                "时长": str(seconds),
                "旁白": narration,
                "字数上限": str(limit),
                "镜头时间": timing,
            },
        ),
        ask,
    )
    if await own_voice_requested(db, payload):
        from yuxi.video.own_voice import spoken_text

        require_own_voice_text_limit(spoken_text(script, narration), seconds)
    return {"script": script, "script_limit": limit}


def _quote_points(model: VideoModel, seconds: int, clarity: str, *, cover_points: float = 0) -> float:
    rate = float(model.resolved_point_rates[clarity])
    return quote_video_points(
        seconds=seconds,
        rate_per_second=rate,
        count=1,
        audio_points=0,
        with_audio=False,
        cover_points=cover_points,
        with_cover=cover_points > 0,
    )


def _empty_cover() -> dict:
    return {
        "enabled": False,
        "title": "",
        "subtitle": "",
        "image_id": "",
        "asset_id": "",
        "prompt_variant": "",
        "prompt_body": "",
        "points": 0,
    }


async def _talking_cover(db: AsyncSession, payload: dict, cases: list[dict]) -> tuple[dict, float]:
    enabled = bool(payload.get("with_cover"))
    if not enabled:
        return _empty_cover(), 0.0
    title = str(payload.get("cover_title") or "").strip()
    subtitle = str(payload.get("cover_subtitle") or "").strip()
    if not title:
        raise HTTPException(status_code=400, detail="请填写封面标题")
    if not subtitle:
        raise HTTPException(status_code=400, detail="请填写封面副标题")
    if len(title) > 60:
        raise HTTPException(status_code=400, detail="封面标题不能超过 60 字")
    if len(subtitle) > 120:
        raise HTTPException(status_code=400, detail="封面副标题不能超过 120 字")
    from yuxi.video.service import require_video_cover_font_fits

    require_video_cover_font_fits(title=title, subtitle=subtitle)
    case_ids = [str(item.get("id") or "") for item in cases]
    image_id = str(payload.get("cover_image_id") or "").strip() or (case_ids[0] if case_ids else "")
    if image_id not in case_ids:
        raise HTTPException(status_code=400, detail="封面图片必须是已选案例图之一")
    image = next(item for item in cases if str(item.get("id") or "") == image_id)
    from yuxi.services.ai_cover_template_service import cover_template_image_model, pick_random_video_cover_prompt

    prompt = await pick_random_video_cover_prompt(db)
    await ensure_cover_backend_for_model(db, await cover_template_image_model(db, prompt.get("variant")))
    setting = await _setting(db)
    cover_points = float(getattr(setting, "cover_points", 8) or 0)
    return {
        "enabled": True,
        "title": title,
        "subtitle": subtitle,
        "image_id": image_id,
        "asset_id": image.get("asset_id") or "",
        "prompt_variant": prompt.get("variant") or "",
        "prompt_body": prompt.get("prompt_body") or "",
        "points": cover_points,
    }, cover_points


async def _talking_assets(
    db: AsyncSession, *, owner_uid: str, payload: dict
) -> tuple[list[dict], dict | None, list[dict]]:
    use_likeness = bool(payload.get("use_likeness"))
    cases = await _case_images(db, owner_uid=owner_uid, image_ids=list(payload.get("image_ids") or []))
    portrait = None
    images = list(cases)
    if use_likeness:
        portrait_id = str(payload.get("portrait_image_id") or "").strip()
        if not portrait_id:
            raise HTTPException(status_code=400, detail="请上传本人形象照")
        if portrait_id in {item["id"] for item in cases}:
            raise HTTPException(status_code=400, detail="本人形象照不要和案例图重复")
        portrait = (
            await _load_video_images(db, owner_uid=owner_uid, image_ids=[portrait_id], roles={portrait_id: "reference"})
        )[0]
        images = [portrait, *cases]
    return cases, portrait, images


async def _freeze_talking_points(
    db: AsyncSession, *, owner_uid: str, model: VideoModel, seconds: int, clarity: str, cover_points: float = 0
) -> float:
    points = _quote_points(model, seconds, clarity, cover_points=cover_points)
    company = await _account(db, COMPANY_OWNER)
    personal = await db.get(VideoPointAccount, owner_uid)
    if company.balance < points:
        raise HTTPException(status_code=400, detail=f"账户积分不足，还差 {round(points - company.balance, 2)} 分")
    if personal is not None and personal.balance < points:
        raise HTTPException(status_code=400, detail=f"员工积分不足，还差 {round(points - personal.balance, 2)} 分")
    company.balance = round(company.balance - points, 2)
    company.frozen = round(company.frozen + points, 2)
    if personal is not None:
        personal.balance = round(personal.balance - points, 2)
        personal.frozen = round(personal.frozen + points, 2)
    return points


async def _build_talking_request(
    db: AsyncSession,
    *,
    cases: list[dict],
    portrait: dict | None,
    images: list[dict],
    narration: str,
    script: str,
    requirements: str,
    spaces: list[str],
    use_likeness: bool,
    subtitle_enabled: bool,
    seconds: int,
    clarity: str,
    model: VideoModel,
    auto_prepare: bool = False,
    prepare_stage: str = "ready",
    cover: dict | None = None,
    own_voice: dict | None = None,
    style: dict | None = None,
) -> dict:
    shot_count = len(cases) + (1 if use_likeness else 0)
    limit = talking_script_limit(seconds, shot_count)
    if subtitle_char_count(script) > limit:
        raise HTTPException(status_code=400, detail=f"分镜脚本不能超过 {limit} 个字")
    voice = ""
    if portrait is not None and not own_voice:
        storage = get_minio_client()
        blob = await storage.adownload_file(portrait["bucket_name"], portrait["object_name"])
        voice = await describe_portrait_voice(blob)
    subtitle = _talking_subtitle(
        script,
        [str(item or "") for item in spaces],
        use_likeness=use_likeness,
        enabled=subtitle_enabled,
    )
    template = await active_talking_prompt(db, use_likeness=use_likeness)
    prompt = _render(
        template.video_prompt,
        {
            "时长": str(seconds),
            "声线": "本人声音" if own_voice else (f"{voice}声音" if voice else "出镜人的声音"),
            "镜头对应": shot_mapping(len(cases), use_likeness=use_likeness),
            "分镜": script,
        },
    )
    hold = ending_hold_text(seconds)
    if hold:
        prompt = f"{prompt}\n{hold}"
    from yuxi.video.own_voice import own_voice_mode, own_voice_uses_model_audio, with_own_voice_prompt

    voice_mode = (
        own_voice_mode(model_name=model.model_name, duration_seconds=seconds, use_likeness=use_likeness)
        if own_voice
        else ""
    )
    if voice_mode:
        prompt = with_own_voice_prompt(prompt, mode=voice_mode, model_name=model.model_name)
    style = style or {}
    prompt = with_talking_style_prompt(prompt, str(style.get("style_text") or ""))
    return {
        "kind": "talking",
        "auto_prepare": auto_prepare,
        "prepare_stage": prepare_stage,
        "prompt": script,
        "provider_prompt": prompt,
        "narration": narration,
        "script": script,
        "requirements": requirements,
        "use_likeness": use_likeness,
        "prompt_id": template.id,
        "voice": voice,
        "spaces": [space_label(str(item or "")) for item in spaces],
        "portrait": portrait,
        "case_images": cases,
        "image_ids": [item["id"] for item in images],
        "images": images,
        "options": {"duration": str(seconds), "aspect": TALKING_ASPECT, "clarity": clarity, "count": 1},
        "with_audio": False,
        "audio_mode": "",
        "audio_id": None,
        "provider_audio": (not bool(own_voice)) or own_voice_uses_model_audio(voice_mode),
        "use_own_voice": bool(own_voice),
        "own_voice": own_voice,
        "own_voice_mode": voice_mode,
        "model_name": model.model_name,
        "provider": model.provider,
        "subtitle": subtitle,
        "cover": cover or _empty_cover(),
        "subtitle_enabled": subtitle_enabled,
        "tag_ids": list(style.get("tag_ids") or []),
        "combo_id": str(style.get("combo_id") or ""),
        "combo_name": str(style.get("combo_name") or ""),
        "tags": list(style.get("tags") or []),
    }


async def create_talking_job(db: AsyncSession, *, owner_uid: str, payload: dict) -> dict:
    setting = await _setting(db)
    require_subtitle_switch(setting, payload)
    if payload.get("subtitle_enabled"):
        require_subtitle_style_enabled(setting, "dot-center")
    seconds = await _duration_seconds(db, payload.get("duration"))
    requirements = _requirements(payload.get("requirements"))
    narration = str(payload.get("narration") or "").strip()
    script = str(payload.get("script") or "").strip()
    if not narration:
        raise HTTPException(status_code=400, detail="请先生成旁白")
    if not script:
        raise HTTPException(status_code=400, detail="请先生成分镜脚本")
    use_likeness = bool(payload.get("use_likeness"))
    from yuxi.video.own_voice import resolve_own_voice, spoken_text

    own_voice = await resolve_own_voice(db, owner_uid=owner_uid, payload=payload)
    if own_voice:
        require_own_voice_text_limit(spoken_text(script, narration), seconds)
    cases, portrait, images = await _talking_assets(db, owner_uid=owner_uid, payload=payload)
    clarity = await _clarity(db, payload.get("clarity"))
    model = await _enabled_model(db, clarity)
    require_model_reference_images(model.model_name, len(images))
    cover, cover_points = await _talking_cover(db, payload, cases)
    points = await _freeze_talking_points(
        db, owner_uid=owner_uid, model=model, seconds=seconds, clarity=clarity, cover_points=cover_points
    )
    raw_spaces = payload.get("spaces") if isinstance(payload.get("spaces"), list) else []
    style = await resolve_talking_style(db, payload.get("tag_ids"))
    request = await _build_talking_request(
        db,
        cases=cases,
        portrait=portrait,
        images=images,
        narration=narration,
        script=script,
        requirements=requirements,
        spaces=[str(item or "") for item in raw_spaces],
        use_likeness=use_likeness,
        subtitle_enabled=bool(payload.get("subtitle_enabled")),
        seconds=seconds,
        clarity=clarity,
        model=model,
        cover=cover,
        own_voice=own_voice,
        style=style,
    )
    job = VideoJob(
        id=_new_id("vjob"),
        batch_id=_new_id("vbatch"),
        owner_uid=owner_uid,
        status="queued",
        points=points,
        model_id=model.id,
        request_json=request,
        result_json={"cover": {"status": "queued"}} if cover.get("enabled") else {},
        progress=0,
    )
    db.add(job)
    db.add(
        VideoPointLedger(
            id=_new_id("vled"),
            owner_uid=owner_uid,
            source=SOURCE_VIDEO,
            task_id=job.id,
            points=points,
            status="frozen",
            summary=f"口播视频冻结 {points} 分" + ("（含封面）" if cover.get("enabled") else ""),
            detail_json={
                "kind": "talking",
                "model_name": model.model_name,
                "duration": seconds,
                "cover_points": cover_points,
            },
        )
    )
    job.updated_at = utc_now_naive()
    await db.flush()
    return job.to_dict()


async def create_talking_job_auto(db: AsyncSession, *, owner_uid: str, payload: dict) -> dict:
    """小程序口播：先建 preparing 任务，worker 内自动旁白/分镜，不改稿。"""
    setting = await _setting(db)
    require_subtitle_switch(setting, payload)
    if payload.get("subtitle_enabled"):
        require_subtitle_style_enabled(setting, "dot-center")
    seconds = await _duration_seconds(db, payload.get("duration"))
    requirements = _requirements(payload.get("requirements"))
    use_likeness = bool(payload.get("use_likeness"))
    from yuxi.video.own_voice import own_voice_mode, own_voice_uses_model_audio, resolve_own_voice

    own_voice = await resolve_own_voice(db, owner_uid=owner_uid, payload=payload)
    cases, portrait, images = await _talking_assets(db, owner_uid=owner_uid, payload=payload)
    clarity = await _clarity(db, payload.get("clarity"))
    model = await _enabled_model(db, clarity)
    require_model_reference_images(model.model_name, len(images))
    cover, cover_points = await _talking_cover(db, payload, cases)
    points = await _freeze_talking_points(
        db, owner_uid=owner_uid, model=model, seconds=seconds, clarity=clarity, cover_points=cover_points
    )
    subtitle_enabled = bool(payload.get("subtitle_enabled"))
    voice_mode = (
        own_voice_mode(model_name=model.model_name, duration_seconds=seconds, use_likeness=use_likeness)
        if own_voice
        else ""
    )
    job = VideoJob(
        id=_new_id("vjob"),
        batch_id=_new_id("vbatch"),
        owner_uid=owner_uid,
        status="preparing",
        points=points,
        model_id=model.id,
        request_json={
            "kind": "talking",
            "auto_prepare": True,
            "prepare_stage": "queued",
            "prompt": "",
            "provider_prompt": "",
            "narration": "",
            "script": "",
            "requirements": requirements,
            "use_likeness": use_likeness,
            "prompt_id": "",
            "voice": "",
            "spaces": [],
            "portrait": portrait,
            "case_images": cases,
            "image_ids": [item["id"] for item in images],
            "images": images,
            "options": {"duration": str(seconds), "aspect": TALKING_ASPECT, "clarity": clarity, "count": 1},
            "with_audio": False,
            "audio_mode": "",
            "audio_id": None,
            "provider_audio": (not bool(own_voice)) or own_voice_uses_model_audio(voice_mode),
            "use_own_voice": bool(own_voice),
            "own_voice": own_voice,
            "own_voice_mode": voice_mode,
            "model_name": model.model_name,
            "provider": model.provider,
            "subtitle": {"enabled": False, "text": "", "lines": []},
            "subtitle_enabled": subtitle_enabled,
            "cover": cover,
            "consented": bool(payload.get("consented")),
        },
        result_json={"cover": {"status": "queued"}} if cover.get("enabled") else {},
        progress=0,
    )
    db.add(job)
    db.add(
        VideoPointLedger(
            id=_new_id("vled"),
            owner_uid=owner_uid,
            source=SOURCE_VIDEO,
            task_id=job.id,
            points=points,
            status="frozen",
            summary=f"口播视频冻结 {points} 分" + ("（含封面）" if cover.get("enabled") else ""),
            detail_json={
                "kind": "talking",
                "auto_prepare": True,
                "model_name": model.model_name,
                "duration": seconds,
                "cover_points": cover_points,
            },
        )
    )
    job.updated_at = utc_now_naive()
    await db.flush()
    return job.to_dict()


async def prepare_talking_job(db: AsyncSession, job_id: str) -> dict:
    """Worker：识图旁白 → 分镜 → 写入 request，状态改为 queued。"""
    job = await db.get(VideoJob, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="口播任务不存在")
    if job.status != "preparing":
        return job.to_dict()
    request = dict(job.request_json or {})
    if request.get("kind") != "talking" or not request.get("auto_prepare"):
        raise HTTPException(status_code=400, detail="这不是自动准备口播任务")
    cases = list(request.get("case_images") or [])
    portrait = request.get("portrait") or None
    images = list(request.get("images") or [])
    use_likeness = bool(request.get("use_likeness"))
    seconds = await _duration_seconds(db, (request.get("options") or {}).get("duration"))
    clarity = str((request.get("options") or {}).get("clarity") or "")
    requirements = _requirements(request.get("requirements"))
    subtitle_enabled = bool(request.get("subtitle_enabled"))
    setting = await _setting(db)
    require_subtitle_switch(setting, {"subtitle_enabled": subtitle_enabled})
    if subtitle_enabled:
        require_subtitle_style_enabled(setting, "dot-center")
    model = await db.get(VideoModel, job.model_id)
    if model is None:
        raise HTTPException(status_code=400, detail="视频模型不存在")

    request["prepare_stage"] = "narration"
    job.request_json = request
    job.progress = 2
    job.updated_at = utc_now_naive()
    await db.flush()

    narration_data = await create_narration(
        db,
        owner_uid=job.owner_uid,
        payload={
            "image_ids": [item.get("id") for item in cases],
            "duration": seconds,
            "requirements": requirements,
            "use_likeness": use_likeness,
            "use_own_voice": bool(request.get("use_own_voice")),
        },
    )
    spaces = [str((item or {}).get("name") or "") for item in narration_data.get("spaces") or []]
    if subtitle_enabled and (not spaces or any(not space_label(item) for item in spaces)):
        logger.warning(
            "talking job %s skipped space subtitle: %s",
            job.id,
            SPACE_SUBTITLE_SKIP_REASON,
        )

    request = dict(job.request_json or {})
    request["prepare_stage"] = "script"
    request["narration"] = narration_data.get("narration") or ""
    request["spaces"] = spaces
    job.request_json = request
    job.progress = 5
    job.updated_at = utc_now_naive()
    await db.flush()

    script_data = await create_script(
        db,
        {
            "narration": request["narration"],
            "use_likeness": use_likeness,
            "use_own_voice": bool(request.get("use_own_voice")),
            "duration": seconds,
            "image_count": len(cases),
            "tag_ids": list(request.get("tag_ids") or []),
        },
    )
    built = await _build_talking_request(
        db,
        cases=cases,
        portrait=portrait,
        images=images,
        narration=request["narration"],
        script=str(script_data.get("script") or "").strip(),
        requirements=requirements,
        spaces=spaces,
        use_likeness=use_likeness,
        subtitle_enabled=subtitle_enabled,
        seconds=seconds,
        clarity=clarity,
        model=model,
        auto_prepare=True,
        prepare_stage="ready",
        cover=dict(request.get("cover") or _empty_cover()),
        own_voice=request.get("own_voice") if isinstance(request.get("own_voice"), dict) else None,
        style={
            "tag_ids": list(request.get("tag_ids") or []),
            "combo_id": str(request.get("combo_id") or ""),
            "combo_name": str(request.get("combo_name") or ""),
            "style_text": talking_style_text(list(request.get("tags") or [])),
            "tags": list(request.get("tags") or []),
        },
    )
    job.request_json = built
    job.status = "queued"
    job.progress = 8
    job.error_message = None
    job.updated_at = utc_now_naive()
    await db.flush()
    return job.to_dict()


async def regenerate_talking_job(db: AsyncSession, *, job_id: str, actor_uid: str, is_admin: bool) -> dict:
    job = await db.get(VideoJob, job_id)
    if job is None or (not is_admin and job.owner_uid != actor_uid):
        raise HTTPException(status_code=404, detail="口播任务不存在")
    if job.status != "failed":
        raise HTTPException(status_code=400, detail="只有生成失败的任务可以重新生成")
    request = dict(job.request_json or {})
    if request.get("kind") != "talking":
        raise HTTPException(status_code=400, detail="这不是口播任务")
    portrait = request.get("portrait") or {}
    cover = dict(request.get("cover") or {})
    payload = {
        "image_ids": [item.get("id") for item in request.get("case_images") or []],
        "portrait_image_id": portrait.get("id") or "",
        "use_likeness": bool(request.get("use_likeness")),
        "consented": True,
        "requirements": request.get("requirements") or "",
        "duration": (request.get("options") or {}).get("duration"),
        "clarity": (request.get("options") or {}).get("clarity") or "",
        "subtitle_enabled": bool(request.get("subtitle_enabled") or (request.get("subtitle") or {}).get("enabled")),
        "with_cover": bool(cover.get("enabled")),
        "cover_title": cover.get("title") or "",
        "cover_subtitle": cover.get("subtitle") or "",
        "cover_image_id": cover.get("image_id") or "",
        "use_own_voice": bool(request.get("use_own_voice")),
        "own_voice_id": str((request.get("own_voice") or {}).get("id") or ""),
        "tag_ids": list(request.get("tag_ids") or []),
    }
    if request.get("auto_prepare"):
        return await create_talking_job_auto(db, owner_uid=job.owner_uid, payload=payload)
    return await create_talking_job(
        db,
        owner_uid=job.owner_uid,
        payload={
            **payload,
            "narration": request.get("narration") or "",
            "script": request.get("script") or "",
            "spaces": list(request.get("spaces") or []),
        },
    )
