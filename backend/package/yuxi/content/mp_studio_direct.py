from __future__ import annotations

import json
import random
import re
from pathlib import Path
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from yuxi.content.generation import DEFAULT_DIRECT_GENERATION_PROMPT, is_start_work_content
from yuxi.content.service_entry_form import CONTENT_TYPE_NAME_TO_DIRECTION
from yuxi.content_cover.ai_cover_prompt import format_case_share_title_parts
from yuxi.services.content_viral_assets import list_viral_assets
from yuxi.services.creative_style_service import list_creative_styles
from yuxi.storage.postgres.models_business import User
from yuxi.storage.postgres.models_content import ContentEmployee

MP_DECORATION_DIRECT_UI = {
    "production_mode": "direct",
    "hidden_sections": ["creative_style", "viral_reference", "generation_prompt", "content_request"],
}

_GENDER_LABEL = {"male": "男", "female": "女"}
_BRAND_NAME = "鸿扬家装"
_CONSTRUCTION_BRAND = "鸿扬家装"
_BRAND_POSITIONING = "定制化家装"
_QUOTE_KEYS = ("基础", "木制品", "主材")
_STAGE_CRAFT_TOPICS = {
    "水电阶段": "水电施工与隐蔽验收",
    "拆改阶段": "拆改施工",
    "泥木阶段": "泥瓦施工",
    "油漆阶段": "油漆施工",
    "竣工交付": "竣工验收",
}

_STYLE_CATALOG: dict[str, dict[str, str]] = {
    "项目经理掏心窝": {
        "label": "项目经理掏心窝",
        "description": "用真诚的语气表达价格透明、团队优势",
    },
    "本地信任型": {
        "label": "本地信任型",
        "description": "本地服务，建立地域信任",
    },
    "案例证明型": {"label": "案例证明型", "description": "用真实案例和落地实际费用建立用户信任"},
    "专业干货型": {
        "label": "专业干货型",
        "description": "工艺讲解、材料对比、验收标准（比如水电、防水、瓷砖铺贴）",
    },
    "极简美学设计型": {
        "label": "极简美学设计型",
        "description": "用色彩搭配、软装、灯光设计、收纳设计，温柔舒缓，偏审美科普，不讲硬工艺",
    },
    "实景案例拆解型": {
        "label": "实景案例拆解型",
        "description": "讲故事，结合真实房子案例，代入感强",
    },
    "痛点共鸣型": {
        "label": "痛点共鸣型",
        "description": "先说明装修会遇到的坑和痛点，再给解决方案",
    },
    "理性设计师": {
        "label": "理性设计师",
        "description": "专业设计，不只为好看，兼顾实用，收纳，动线的设计师",
    },
}

_QUOTE_STYLE_KEYS = ("项目经理掏心窝", "本地信任型", "案例证明型", "痛点共鸣型")
_KNOWLEDGE_STYLE_KEYS = ("实景案例拆解型", "极简美学设计型")

_STYLES_BY_TYPE_NAME: dict[str, tuple[str, ...]] = {
    "装修报价清单": _QUOTE_STYLE_KEYS,
    "报价清单": _QUOTE_STYLE_KEYS,
    "施工报价": _QUOTE_STYLE_KEYS,
    "装修避坑分享": _QUOTE_STYLE_KEYS,
    "避坑分享": _QUOTE_STYLE_KEYS,
    "装修省钱攻略": _QUOTE_STYLE_KEYS,
    "省钱攻略": _QUOTE_STYLE_KEYS,
    "装修知识科普": _KNOWLEDGE_STYLE_KEYS,
    "知识科普": _KNOWLEDGE_STYLE_KEYS,
    "人设自荐": ("理性设计师",),
    "装修人设自荐": ("理性设计师",),
}
_PROMPT_STYLE_NAMES = {
    "工艺施工展示": "工艺施工展示",
    "工艺展示": "工艺施工展示",
    "装修案例分享": "装修案例分享",
    "案例分享": "装修案例分享",
}
_PROMPT_STYLE_PATH = Path(__file__).resolve().parent / "data" / "content_style_prompts.json"
_CT_TO_CANONICAL_STYLE_TYPE_NAME = {
    "CT01": "装修案例分享",
    "CT02": "装修报价清单",
    "CT03": "装修避坑分享",
    "CT04": "装修省钱攻略",
    "CT05": "施工报价",
    "CT07": "人设自荐",
}


def _canonical_style_type_name(content_type_code: str | None, content_type_name: str) -> str:
    """将内容类型名称/方向码解析为创作风格表中的 canonical 名称。"""
    name = _text(content_type_name)
    if name in _STYLES_BY_TYPE_NAME:
        return name
    direction = CONTENT_TYPE_NAME_TO_DIRECTION.get(name)
    if direction:
        canonical = _CT_TO_CANONICAL_STYLE_TYPE_NAME.get(direction)
        if canonical:
            return canonical
        if direction == "CT06":
            return "装修知识科普" if any(token in name for token in ("科普", "知识")) else "工艺施工展示"
    code = _text(content_type_code)
    if code == "CT06":
        return "装修知识科普" if any(token in name for token in ("科普", "知识")) else "工艺施工展示"
    return _CT_TO_CANONICAL_STYLE_TYPE_NAME.get(code, name)


def _prompt_style_options(content_type_name: str) -> list[dict[str, str]]:
    catalog_name = _PROMPT_STYLE_NAMES.get(content_type_name)
    if not catalog_name:
        return []
    catalog = json.loads(_PROMPT_STYLE_PATH.read_text(encoding="utf-8"))
    items = catalog.get(catalog_name) or []
    options: list[dict[str, str]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        label = _text(item.get("label"))
        prompt = _text(item.get("prompt"))
        if not label or not prompt:
            continue
        options.append({"label": label, "description": _text(item.get("description")), "prompt": prompt})
    return options


def _text(value: Any) -> str:
    return str(value or "").strip()


def _region_text(value: Any) -> str:
    if isinstance(value, dict):
        return " ".join(_text(value.get(key)) for key in ("province", "city", "district") if _text(value.get(key)))
    return _text(value)


def _compact_list(*values: Any) -> list[str] | None:
    items: list[str] = []
    for value in values:
        if isinstance(value, list):
            items.extend(_text(item) for item in value if _text(item))
        else:
            text = _text(value)
            if text:
                items.append(text)
    if not items:
        return None
    return list(dict.fromkeys(items))


def _compact_facts(facts: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in facts.items() if value not in (None, "", [], {})}


def _lock_frame_area(raw: str, seed: str) -> str | None:
    value = _text(raw)
    if not value:
        return None
    ranged = re.match(r"^(\d+)\s*[-~～到至]\s*(\d+)", value)
    if ranged:
        low, high = int(ranged.group(1)), int(ranged.group(2))
        key = f"{seed}|{low}-{high}"
        digest = 0
        for char in key:
            digest = (digest * 31 + ord(char)) & 0xFFFFFFFF
        return f"{low + (digest % (high - low + 1))}㎡"
    plus = re.match(r"^(\d+)\s*(?:㎡|m²|m2|平米|平)?\s*(?:以上|起)$", value, re.I)
    if plus:
        return f"{int(plus.group(1)) + 1}㎡"
    concrete = re.match(r"^(\d+)\s*(?:㎡|m²|m2|平米|平)?$", value)
    return f"{concrete.group(1)}㎡" if concrete else value


def creative_style_options(content_type_code: str | None, content_type_name: str) -> list[dict[str, str]]:
    name = _canonical_style_type_name(content_type_code, content_type_name)
    prompted = _prompt_style_options(name)
    if prompted:
        return prompted
    keys = _STYLES_BY_TYPE_NAME.get(name)
    if not keys:
        return []
    options: list[dict[str, str]] = []
    for key in keys:
        item = _STYLE_CATALOG.get(key)
        if item is not None:
            options.append(item)
    return options


def pick_random_creative_style(content_type_code: str | None, content_type_name: str) -> dict[str, str]:
    options = creative_style_options(content_type_code, content_type_name)
    if not options:
        raise ValueError("no creative styles for content type")
    picked = random.choice(options)
    style = {"name": picked["label"], "instruction": picked["description"]}
    prompt = _text(picked.get("prompt"))
    if prompt:
        style["prompt"] = prompt
    return style


def _build_persona(employee: ContentEmployee, user: User) -> dict[str, Any]:
    gender = _GENDER_LABEL.get(str(employee.gender or ""), str(employee.gender or ""))
    age = "" if employee.age is None else str(employee.age)
    department = ""
    if user.department_id:
        department = str(getattr(user, "department_name", "") or "")
    return {
        "name": employee.name or user.username or "",
        "employeeCode": employee.employee_code or "",
        "loginAccount": employee.login_account or user.phone_number or "",
        "gender": gender,
        "age": age,
        "role": employee.role or user.role or "",
        "currentBranch": employee.current_branch or "",
        "currentDepartment": department,
    }


def _format_service_years(raw: Any) -> str:
    value = _text(raw)
    if not value:
        return ""
    return value if "年" in value else f"{value}年"


def _persona_for_generation(persona: dict[str, Any]) -> dict[str, Any]:
    """装修家居对外生成输入：去掉员工姓名、工号与登录账号，避免模型写入成品。"""
    blocked = {"name", "employeeCode", "loginAccount"}
    return {key: value for key, value in persona.items() if key not in blocked and _text(value)}


def _build_persona_fact(persona: dict[str, Any], *, job: str = "", years: str = "", region: str = "") -> str:
    org = f"{persona.get('currentBranch', '')}{persona.get('currentDepartment', '')}"
    parts: list[str] = []
    if persona.get("age"):
        parts.append(f"{persona['age']}岁")
    role_text = job or persona.get("role") or ""
    if role_text:
        parts.append(role_text)
    if years:
        parts.append(f"从业{years}")
    if region:
        parts.append(f"服务{region}")
    if org.strip():
        parts.append(org.strip())
    return "，".join(part for part in parts if part)


def _build_persona_from_payload(payload: dict[str, Any]) -> dict[str, Any]:
    persona = payload.get("persona")
    return dict(persona) if isinstance(persona, dict) else {}


def _build_facts(
    type_name: str,
    persona: dict[str, Any],
    business_variables: dict[str, Any],
    *,
    audience_tags: list[str] | None = None,
) -> dict[str, Any]:
    community = _text(business_variables.get("楼盘信息"))
    frame_area = _text(business_variables.get("外框面积"))
    style = _text(business_variables.get("设计风格"))
    audience_target = _text(business_variables.get("目标人群"))
    household = _text(business_variables.get("居住人口"))
    process_type = _text(business_variables.get("工艺类型"))
    process_name = _text(business_variables.get("工艺名称"))
    project_stage = _text(business_variables.get("项目阶段"))
    stage_topic = _STAGE_CRAFT_TOPICS.get(project_stage, project_stage)
    budget_text = "；".join(
        f"{key} {_text(business_variables.get(key))}" for key in _QUOTE_KEYS if _text(business_variables.get(key))
    )
    is_craft = type_name in {"工艺施工展示", "工艺展示"}
    is_quote = type_name in {"装修报价清单", "报价清单"}
    is_case = type_name in {"装修案例分享", "案例分享"}
    is_knowledge = type_name in {"装修知识科普", "知识科普"}
    is_persona = type_name in {"人设自荐", "装修人设自荐"}
    region = _region_text(business_variables.get("所在区域"))
    job = _text(business_variables.get("岗位"))
    years = _format_service_years(business_variables.get("从业年限"))
    craft_parts = _compact_list(process_type, process_name, "" if process_type else stage_topic)
    locked_area = _lock_frame_area(frame_area, persona.get("employeeCode") or community)
    price_items = [f"{key} {_text(business_variables.get(key))}" for key in _QUOTE_KEYS if _text(business_variables.get(key))]
    process: list[str] | None
    result = ""
    case_subtitle: str | None = None
    if is_quote:
        process = _compact_list(f"{_BRAND_POSITIONING}交付", style)
        result = " ".join(part for part in (community, locked_area, style, f"施工{_CONSTRUCTION_BRAND}") if part)
    elif is_case:
        process = _compact_list(f"{_BRAND_POSITIONING}交付")
        case_title, case_subtitle = format_case_share_title_parts(form_values=business_variables)
        result = case_title or " ".join(part for part in (community, locked_area, style) if part)
        case_subtitle = case_subtitle or None
    elif is_knowledge:
        process = craft_parts or _compact_list(f"{_BRAND_POSITIONING}交付")
        result = (
            f"看懂{process_name}的判断标准与验收要点"
            if process_name
            else f"看懂{process_type or style or '装修工艺'}该怎么判断"
        )
    elif is_persona:
        process = _compact_list(f"{job}服务" if job else f"{_BRAND_POSITIONING}服务")
        result = "，".join(
            part
            for part in (
                f"{region}{job}" if region and job else job or region,
                f"从业{years}" if years else "",
                "可对接咨询",
            )
            if part
        )
    elif is_craft:
        process = craft_parts
        result = "".join(part for part in (project_stage, f"按工艺规范落实{process_name}" if process_name else "") if part)
    else:
        process = _compact_list(style, frame_area) or _compact_list(f"{_BRAND_POSITIONING}交付")
        result = " ".join(
            part for part in (community, locked_area or frame_area, style, f"施工{_CONSTRUCTION_BRAND}") if part
        )
    persona_fact = _build_persona_fact(persona, job=job, years=years, region=region)
    if audience_tags:
        audience = _compact_list(household, *audience_tags) or _compact_list(*audience_tags)
    else:
        audience = _compact_list(household, audience_target) or _compact_list("装修业主")
    return _compact_facts(
        {
            "persona_fact": f"{persona_fact}。" if persona_fact else None,
            "process": process,
            "craft_role": audience if is_knowledge else None,
            "result": _text(result) or None,
            "case_subtitle": _text(case_subtitle) or None,
            "product": (
                f"{_BRAND_NAME}{job or _BRAND_POSITIONING}服务"
                if is_persona
                else process_name
                or process_type
                or (f"{community}{_BRAND_POSITIONING}项目" if community else f"{_BRAND_POSITIONING}项目")
                if is_knowledge
                else f"{community}{_BRAND_POSITIONING}项目"
                if community
                else f"{_BRAND_POSITIONING}项目"
            ),
            "location": " · ".join(part for part in (region, community) if part) or None,
            "case_background": community or None,
            "scene": (project_stage or style) if is_craft else style or project_stage or None,
            "audience": audience,
            "quantity": locked_area or frame_area or None,
            "price": (_compact_list(*price_items) or _compact_list(budget_text)) if is_quote or is_case else None,
            "quote_type": "budget" if is_quote or (is_case and price_items) else None,
        }
    )


def build_content_request_payload(
    *,
    employee: ContentEmployee,
    user: User,
    content_type_name: str,
    content_type_id: str,
    content_type_code: str,
    business_variables: dict[str, Any],
    audience_tags: list[str] | None = None,
) -> dict[str, Any]:
    persona = _build_persona(employee, user)
    filled = {
        key: value
        for key, value in business_variables.items()
        if (isinstance(value, list) and any(_text(item) for item in value)) or _text(value)
    }
    type_code = CONTENT_TYPE_NAME_TO_DIRECTION.get(content_type_name) or (
        "CT08" if is_start_work_content(content_type_code, content_type_name) else content_type_code
    )
    return {
        "contentType": {
            "typeName": content_type_name,
            "contentTypeId": content_type_id,
            "contentTypeCode": type_code,
        },
        "persona": _persona_for_generation(persona),
        "businessVariables": filled,
        "facts": _build_facts(content_type_name, persona, filled, audience_tags=audience_tags),
    }


def format_content_request_json(**kwargs: Any) -> str:
    return f"{json.dumps(build_content_request_payload(**kwargs), ensure_ascii=False, indent=2)}\n"


async def pick_random_ready_viral_asset_id(
    db: AsyncSession,
    user: User,
    *,
    industry_slug: str,
    content_type_code: str,
) -> str:
    result = await list_viral_assets(
        db,
        user,
        industry_slug=industry_slug,
        ready_only=True,
        content_type_code=content_type_code,
        limit=100,
    )
    items = [
        item
        for item in result.get("items") or []
        if (item.get("reference_card") or {}).get("content_type_code") == content_type_code
    ]
    if not items:
        raise LookupError("no ready viral assets")
    return str(random.choice(items)["id"])


async def _pick_managed_creative_style(db: AsyncSession, content_type_id: str) -> dict[str, str] | None:
    if db is None or not _text(content_type_id):
        return None
    result = await list_creative_styles(db, content_type_id=content_type_id, enabled_only=True)
    options: list[dict[str, str]] = []
    for item in result.get("creative_styles") or []:
        name = _text(item.get("name"))
        if not name:
            continue
        style = {"name": name, "instruction": _text(item.get("description")) or name}
        prompt = _text(item.get("prompt"))
        if prompt:
            style["prompt"] = prompt
        options.append(style)
    if not options:
        return None
    return random.choice(options)


def build_mp_review_notes_direct_defaults(
    employee: ContentEmployee,
    user: User,
    *,
    content_type_name: str,
    content_type_id: str,
    content_type_code: str,
    business_variables: dict[str, Any],
) -> dict[str, Any]:
    return {
        "generation_prompt": "站在业主角度写好评笔记，用好评笔记知识库里的真实服务场景填充标题、正文和话题。",
        "creative_style": {},
        "user_request": format_content_request_json(
            employee=employee,
            user=user,
            content_type_name=content_type_name,
            content_type_id=content_type_id,
            content_type_code=content_type_code,
            business_variables=business_variables,
        ),
    }


async def build_mp_decoration_direct_defaults(
    db: AsyncSession,
    employee: ContentEmployee,
    user: User,
    *,
    content_type_name: str,
    content_type_id: str,
    content_type_code: str,
    business_variables: dict[str, Any],
    industry_slug: str = "decoration",
) -> dict[str, Any]:
    try:
        creative_style = pick_random_creative_style(content_type_code, content_type_name)
    except ValueError as exc:
        if str(exc) != "no creative styles for content type":
            raise
        creative_style = await _pick_managed_creative_style(db, content_type_id)
        if creative_style is None:
            raise
    try:
        viral_asset_id = await pick_random_ready_viral_asset_id(
            db,
            user,
            industry_slug=industry_slug,
            content_type_code=content_type_code,
        )
    except LookupError:
        if not is_start_work_content(content_type_code, content_type_name):
            raise
        viral_asset_id = ""
    from yuxi.services.target_audience_tag_service import enrich_studio_user_request_json

    user_request = format_content_request_json(
        employee=employee,
        user=user,
        content_type_name=content_type_name,
        content_type_id=content_type_id,
        content_type_code=content_type_code,
        business_variables=business_variables,
    )
    user_request = await enrich_studio_user_request_json(user.uid, user_request)
    prompt = _text(creative_style.get("prompt"))
    return {
        "generation_prompt": prompt or DEFAULT_DIRECT_GENERATION_PROMPT,
        "creative_style": {
            "name": creative_style.get("name") or "",
            "instruction": creative_style.get("instruction") or "",
        },
        "viral_asset_id": viral_asset_id,
        "user_request": user_request,
    }
