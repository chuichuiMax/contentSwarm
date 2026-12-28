from __future__ import annotations

import json
import random
import re
import time
from pathlib import Path
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from yuxi.agents import load_chat_model, resolve_chat_model_spec
from yuxi.utils.line_breaks import normalize_escaped_newlines, normalize_published_body
from yuxi.content.model.forbidden_words import replace_forbidden_words
from yuxi.content.schemas import ContentArtifactAIEditOutput, ReviewReport
from yuxi.content.title_rules import apply_title_rules, title_needs_rewrite, title_rule_instructions
from yuxi.content.v3.modular_rules import merge_pinned_topics, topic_region_name
from yuxi.utils.logging_config import logger

SKILLS_ROOT = Path(__file__).resolve().parents[1] / "agents" / "skills" / "buildin"
DEFAULT_DIRECT_GENERATION_PROMPT = "使用我给你的一些元素，根据爆文 换一种表达方式 符合当地的口吻"


def default_generation_prompt(content_type_name: str) -> str:
    """没有创作风格时，按内容类型给一条可直接生成的提示词。"""

    name = str(content_type_name or "").strip() or "装修内容"
    return (
        f"写一篇小红书笔记，内容类型是「{name}」。"
        "结合业务数据和图片，用口语短句写标题和正文。"
        "标题不超过20个字。正文每句单独成段。"
        "不要编造数据里没有的金额、小区和人名。"
    )
DIRECT_TITLE_MAX_CHARS = 20
DIRECT_TOPIC_LIMIT = 10
DIRECT_BODY_MIN_CHARS = 120
DIRECT_BODY_MIN_PARAGRAPHS = 3
RECENT_IMAGE_TOPIC_LIMIT = 20
_TOPIC_REGION_KEYS = ("所在区域", "city", "location", "region", "serviceCity")
SKILL_VERSIONS = {
    "content-value-analyzer": "1.3.0",
    "content-strategy-planner": "4.0.1",
    "content-evidence-researcher": "3.2.0",
    "strategy-product-researcher": "1.1.0",
    "content-title-generator": "2.0.0",
    "content-outline-builder": "2.0.0",
    "content-body-generator": "2.1.0",
    "persona-style-polisher": "1.1.0",
    "content-reviewer": "1.3.0",
    "content-visual-planner": "1.4.0",
    "content-cover-generator": "1.2.0",
    "content-visual-reviewer": "1.1.0",
}


_TITLE_SUFFIX_FRAGMENTS = (
    "费用",
    "明细",
    "清单",
    "攻略",
    "案例",
    "来啦",
    "参考",
    "透明",
    "施工",
    "装修",
)


_HASHTAG = re.compile(r"[#＃]([0-9A-Za-z_\u4e00-\u9fff]{1,20})")
_TAG_LABEL_LINE = re.compile(r"^(?:发布标签|标签|话题)\s*[:：]\s*(.*)$")
_TAG_TOKEN = re.compile(r"^[0-9A-Za-z_\u4e00-\u9fff]{2,16}$")
_SENTENCE_PUNCT = re.compile(r"[。！？!?；;]")
_EMOJI = re.compile(
    "["
    "\U0001F300-\U0001FAFF"
    "\U00002700-\U000027BF"
    "\U0001F600-\U0001F64F"
    "\U0001F680-\U0001F6FF"
    "]"
)


def text_has_emoji(text: str) -> bool:
    return bool(_EMOJI.search(text or ""))


_CTA_MARKERS = re.compile(
    r"(收藏|评论区|留言|关注我|对照一遍|照着对|进场对照|想弄明白|想看工地|想弄清)"
)


def direct_body_too_short(body: str) -> bool:
    """直生正文过短：单句钩子或缺少分段。"""
    text = (body or "").strip()
    if not text:
        return True
    compact = re.sub(r"\s+", "", text)
    if len(compact) < DIRECT_BODY_MIN_CHARS:
        return True
    paragraphs = [part.strip() for part in re.split(r"\n\s*\n", text) if part.strip()]
    if len(paragraphs) >= DIRECT_BODY_MIN_PARAGRAPHS:
        return False
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return len(lines) < DIRECT_BODY_MIN_PARAGRAPHS


def craft_body_too_short(body: str) -> bool:
    """兼容旧调用。"""
    return direct_body_too_short(body)


def viral_structure_block(viral_source: dict[str, Any]) -> str:
    """仿写爆款时注入结构参考，不默认让模型看见完整复制指令外的正文。"""
    if not isinstance(viral_source, dict):
        return ""
    body = str(viral_source.get("body") or "").strip()
    if not body:
        return ""
    title = str(viral_source.get("title") or "").strip()
    trimmed = body if len(body) <= 4000 else f"{body[:4000]}…"
    return (
        "参考爆款结构（只学段落节奏与信息层次，不要照抄题材、句子和案例细节；"
        "爆款里的城市、区县、小区名一律不要写入成品，地区以业务数据为准，"
        "必须按本篇业务数据与图片改写）：\n"
        f"爆款标题：{title}\n"
        f"爆款正文：\n{trimmed}\n\n"
    )


_OUT_OF_SCOPE_LOCATION_MARKERS = (
    "浦东新区",
    "浦东",
    "陆家嘴",
    "上海",
    "北京",
    "广州",
    "深圳",
    "杭州",
    "南京",
    "武汉",
    "成都",
    "重庆",
    "西安",
    "苏州",
    "天津",
    "青岛",
    "厦门",
    "福州",
    "合肥",
    "郑州",
    "昆明",
    "哈尔滨",
    "沈阳",
    "大连",
    "黄浦",
    "闵行",
    "徐汇",
    "静安",
    "杨浦",
    "长宁",
    "虹口",
    "普陀",
    "奉贤",
    "松江",
    "嘉定",
    "宝山",
    "青浦",
    "金山",
    "崇明",
)


def _allowed_localities(user_request: str) -> frozenset[str]:
    allowed: set[str] = set()
    region = _request_business_value(user_request, "所在区域")
    if region:
        allowed.add(region)
        if city := topic_region_name(region):
            allowed.add(city)
    project = _request_business_value(user_request, "楼盘信息")
    if project:
        allowed.add(project)
    try:
        payload = json.loads(user_request)
    except json.JSONDecodeError:
        return frozenset(allowed)
    if not isinstance(payload, dict):
        return frozenset(allowed)
    facts = payload.get("facts")
    if isinstance(facts, dict):
        location = str(facts.get("location") or "")
        for part in re.split(r"[·|/\s,，]+", location):
            token = part.strip().removesuffix("市")
            if len(token) >= 2:
                allowed.add(token)
        background = str(facts.get("case_background") or "").strip()
        if background:
            allowed.add(background)
        product = str(facts.get("product") or "").strip()
        if product:
            allowed.add(product)
    return frozenset(allowed)


def _location_marker_allowed(marker: str, allowed: frozenset[str]) -> bool:
    for item in allowed:
        if marker in item or item in marker:
            return True
    return False


def body_has_unauthorized_locality(text: str, user_request: str) -> bool:
    """正文/标题是否出现业务数据未包含的外地地名。"""
    allowed = _allowed_localities(user_request)
    if not allowed:
        return False
    haystack = text or ""
    for marker in _OUT_OF_SCOPE_LOCATION_MARKERS:
        if marker not in haystack:
            continue
        if _location_marker_allowed(marker, allowed):
            continue
        return True
    return False


def _location_grounding_block(user_request: str) -> str:
    region = _request_business_value(user_request, "所在区域")
    project = _request_business_value(user_request, "楼盘信息")
    allowed = _allowed_localities(user_request)
    if not region and not project and not allowed:
        return ""
    lines = ["地区与楼盘以业务数据为准。爆款参考里的城市、区县、小区名不要照抄进标题或正文。"]
    if region:
        lines.append(f"本篇所在区域：{region}。")
    if project:
        lines.append(f"本篇楼盘/项目：{project}。")
    if allowed:
        sample = "、".join(sorted(allowed)[:8])
        lines.append(
            f"地名只能使用业务数据中的范围（如 {sample}），"
            "禁止写浦东、上海、北京等与业务无关的城市或区县。"
        )
    return "\n".join(lines) + "\n\n"


def body_has_cta(body: str) -> bool:
    """正文末尾是否有引流收尾（收藏/评论区留言等互动引导）。"""
    paragraphs = [part.strip() for part in re.split(r"\n\s*\n", body or "") if part.strip()]
    if not paragraphs:
        return False
    return bool(_CTA_MARKERS.search("\n".join(paragraphs[-2:])))


_SENTENCE_END = re.compile(r"(?<=[。！？!?])\s*")


def trim_cta_to_single_sentence(body: str) -> str:
    """引流收尾只保留一句：去掉末尾多余的收藏/留言堆叠。"""
    text = (body or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        return text
    paragraphs = [part.strip() for part in re.split(r"\n\s*\n", text) if part.strip()]
    if not paragraphs:
        return text
    index = len(paragraphs)
    while index > 0 and _CTA_MARKERS.search(paragraphs[index - 1]):
        index -= 1
    cta_blocks = paragraphs[index:]
    if not cta_blocks:
        return "\n\n".join(paragraphs)
    sentences = [
        part.strip()
        for part in _SENTENCE_END.split("\n".join(cta_blocks))
        if part.strip()
    ]
    cta_sentences = [sentence for sentence in sentences if _CTA_MARKERS.search(sentence)]
    if not cta_sentences:
        return "\n\n".join(paragraphs)
    chosen = next((sentence for sentence in cta_sentences if "留言" in sentence), cta_sentences[0])
    if not re.search(r"[。！？!?]$", chosen):
        chosen = f"{chosen}。"
    return "\n\n".join([*paragraphs[:index], chosen])


def _tag_tokens(text: str) -> list[str]:
    return [part for part in re.split(r"[\s,，、#＃]+", text.strip()) if part]


def detach_publish_tags(body: str, topics: list[str]) -> tuple[str, list[str]]:
    """把正文里的发布标签移出正文，并入话题列表。"""

    extracted: list[str] = []
    kept: list[str] = []
    for line in body.splitlines():
        stripped = line.strip()
        labeled = _TAG_LABEL_LINE.match(stripped)
        if labeled:
            extracted.extend(_tag_tokens(labeled.group(1)))
            continue
        tags = _HASHTAG.findall(stripped)
        if tags:
            extracted.extend(tags)
            rest = _HASHTAG.sub("", stripped)
            rest = re.sub(r"[\s,，、]+", " ", rest).strip()
            if rest:
                kept.append(rest)
            continue
        kept.append(line)
    while kept and not kept[-1].strip():
        kept.pop()
    if kept:
        last = kept[-1].strip()
        tokens = _tag_tokens(last)
        if (
            len(tokens) >= 2
            and all(_TAG_TOKEN.fullmatch(token) for token in tokens)
            and not _SENTENCE_PUNCT.search(last)
        ):
            extracted.extend(tokens)
            kept.pop()
            while kept and not kept[-1].strip():
                kept.pop()
    return "\n".join(kept).strip(), [*topics, *extracted]


def avoid_recent_image_topics(topics: list[str], *, limit: int = RECENT_IMAGE_TOPIC_LIMIT) -> list[str]:
    """去掉固定标签，留下最近用过、这次看图时尽量避开的标签。"""

    kept: list[str] = []
    seen: set[str] = set()
    for item in topics:
        text = str(item or "").strip().lstrip("#").strip()
        if (
            not text
            or text in seen
            or text in {"装修避坑", "鸿扬家装"}
            or text.endswith("装修公司推荐")
        ):
            continue
        seen.add(text)
        kept.append(text)
        if len(kept) >= limit:
            break
    return kept


def append_topics_within_limit(topics: list[str], extras: list[str], *, limit: int = DIRECT_TOPIC_LIMIT) -> list[str]:
    """在已有话题后补足标签，总数不超过上限。"""

    merged: list[str] = []
    seen: set[str] = set()
    for item in [*topics, *extras]:
        text = str(item or "").strip().lstrip("#").strip()
        if not text or text in seen:
            continue
        seen.add(text)
        merged.append(text)
        if len(merged) >= limit:
            break
    return merged


def _region_from_user_request(user_request: str) -> str:
    try:
        payload = json.loads(user_request)
    except json.JSONDecodeError:
        return ""
    if not isinstance(payload, dict):
        return ""
    sources: list[Any] = []
    for key in ("businessVariables", "business_variables", "form_values"):
        section = payload.get(key)
        if isinstance(section, dict):
            sources.extend(section.get(name) for name in _TOPIC_REGION_KEYS)
    facts = payload.get("facts")
    if isinstance(facts, dict):
        sources.append(facts.get("location"))
    for value in sources:
        if name := topic_region_name(value):
            return name
    return ""


def _direct_request_content_type(user_request: str) -> tuple[str, str]:
    try:
        data = json.loads(user_request)
    except json.JSONDecodeError:
        return "", ""
    content_type = data.get("contentType") if isinstance(data, dict) else {}
    if not isinstance(content_type, dict):
        return "", ""
    return str(content_type.get("contentTypeCode") or "").strip(), str(content_type.get("typeName") or "").strip()


CASE_SHARE_CONTENT_NAMES = frozenset({"装修案例分享", "案例分享"})
CRAFT_CONTENT_NAMES = frozenset({"工艺施工展示"})
START_WORK_CONTENT_NAMES = frozenset({"开工", "开工记录"})
CASE_SHARE_FIXED_TOPICS = ("装修", "装修案例", "鸿扬家装")
# 案例分享 topics 只留风格名；画面细部/硬装构件/家具词不当作风格标签。
_CASE_SHARE_DETAIL_TAG = re.compile(
    r"(灯|石材|背景墙|柜|沙发|茶几|岛台|岩板|木饰面|吊顶|踢脚|窗帘|地毯|造型墙|地砖|瓷砖|地板|开关|插座)"
)
_CTA_COMMENT_KEYWORD = re.compile(
    r"(留言\s*)([「『\"'“‘【])\s*([^」』\"'”’】]{1,12})\s*([」』\"'”’】])"
)
_CASE_CRAFT_LEAK = re.compile(
    r"(收口处|收口节点|工序|验收|进场时|进场对照|进场那|龙骨|腻子|靠尺|塞尺|"
    r"找平|封板|嵌缝|基层|螺钉|工艺点|施工节点|隐蔽工程|挨个比|没细说)"
)
# 案例分享正文过细：逐件写构件/灯具/触感等画面细部。
_CASE_OVER_DETAIL = re.compile(
    r"(摸起来|挂着|一块一块|错着落|纸灯|灯笼|木纹|搭上去|肩膀上|手臂搭|"
    r"上面挂着|两只|逐一|逐件|一一介绍|触感|摸着|照到我|拼的墙|"
    r"茶几上|抱枕|杯垫|柜门缝|抽屉缝|摆件细节)"
)


def is_case_share_content(content_type_code: str, content_type_name: str) -> bool:
    name = str(content_type_name or "").strip()
    code = str(content_type_code or "").strip()
    return name in CASE_SHARE_CONTENT_NAMES or code == "CT01"


def is_craft_content(content_type_code: str, content_type_name: str) -> bool:
    name = str(content_type_name or "").strip()
    code = str(content_type_code or "").strip()
    return name in CRAFT_CONTENT_NAMES or code == "CT06"


def is_start_work_content(content_type_code: str, content_type_name: str) -> bool:
    name = str(content_type_name or "").strip()
    code = str(content_type_code or "").strip()
    return name in START_WORK_CONTENT_NAMES or name.startswith("开工") or code == "CT08"


def cta_comment_keyword(content_type_code: str, content_type_name: str) -> str:
    """评论区留言关键词：按内容类型固定为工艺/案例/开工。"""
    if is_craft_content(content_type_code, content_type_name):
        return "工艺"
    if is_case_share_content(content_type_code, content_type_name):
        return "案例"
    if is_start_work_content(content_type_code, content_type_name):
        return "开工"
    return ""


def rewrite_cta_comment_keyword(body: str, keyword: str) -> str:
    """把引流里的留言「风格简称」等改成内容类型关键词。"""
    token = str(keyword or "").strip()
    if not token:
        return body or ""

    def _replace(match: re.Match[str]) -> str:
        current = match.group(3).strip()
        if current == token:
            return match.group(0)
        return f"{match.group(1)}{match.group(2)}{token}{match.group(4)}"

    return _CTA_COMMENT_KEYWORD.sub(_replace, body or "")


def case_body_has_craft_content(body: str) -> bool:
    """案例分享正文是否混入工序/验收/收口等工艺表述。"""
    return bool(_CASE_CRAFT_LEAK.search(body or ""))


def case_body_is_over_detailed(body: str) -> bool:
    """案例分享正文是否把画面细部写得过细（构件拼法、灯具、触感等）。"""
    return len(_CASE_OVER_DETAIL.findall(body or "")) >= 2


def _request_business_value(user_request: str, key: str) -> str:
    try:
        payload = json.loads(user_request)
    except json.JSONDecodeError:
        return ""
    if not isinstance(payload, dict):
        return ""
    for section_name in ("businessVariables", "business_variables", "form_values"):
        section = payload.get(section_name)
        if isinstance(section, dict):
            text = str(section.get(key) or "").strip()
            if text:
                return text
    return ""


def _case_share_tag(value: Any) -> str:
    text = str(value or "").strip().lstrip("#").strip()
    if not text or len(text) > 16 or _SENTENCE_PUNCT.search(text):
        return ""
    return text


def _case_share_style_tag(value: Any) -> str:
    text = _case_share_tag(value)
    if not text or text in CASE_SHARE_FIXED_TOPICS or _CASE_SHARE_DETAIL_TAG.search(text):
        return ""
    return text


_STYLE_SUFFIX = re.compile(r"(风|风格|印象|风情|主义)$")


def _format_case_share_style_topic(value: Any) -> str:
    """短风格名补「风」：现代 → 现代风；已有后缀或长名保持原样。"""

    text = _case_share_style_tag(value)
    if not text:
        return ""
    if _STYLE_SUFFIX.search(text) or len(text) > 3:
        return text
    return f"{text}风"


def _format_case_share_region_topic(value: Any) -> str:
    """城市标签写成「城市+装修」：长沙 → 长沙装修。"""

    text = _case_share_tag(value)
    if not text:
        return ""
    if text.endswith("装修"):
        return text
    return f"{text}装修"


def case_share_topics(model_topics: list[str], user_request: str, *, image_attached: bool) -> list[str]:
    """案例分享风格标签优先用表单「设计风格」，不用模型误认的中古/原木等。缺风格或地域时跳过。"""

    # 表单已选定风格时以表单为准；封面 field 也写的是同一套风格，避免 topics 和画面文案打架。
    style = _format_case_share_style_topic(_request_business_value(user_request, "设计风格"))
    if not style and image_attached:
        for item in model_topics:
            text = _format_case_share_style_topic(item)
            if text:
                style = text
                break
    region_raw = _request_business_value(user_request, "所在区域")
    region = _format_case_share_region_topic(topic_region_name(region_raw) or region_raw)
    selected = [item for item in (style, region, *CASE_SHARE_FIXED_TOPICS) if item]
    return append_topics_within_limit([], selected)


def _extend_incomplete_title_suffix(head: str, full: str, *, max_overflow: int = 2) -> str:
    """硬截断后若落在常见双字词中间（如「费|用」），补全词尾，避免句式残缺。"""

    if len(head) >= len(full):
        return head
    tail = full[len(head) : len(head) + max_overflow]
    if not tail:
        return head
    for suffix in _TITLE_SUFFIX_FRAGMENTS:
        if len(suffix) < 2:
            continue
        if head.endswith(suffix[0]) and tail.startswith(suffix[1:]):
            completed = head + suffix[1:]
            if len(completed) <= len(head) + max_overflow:
                return completed
    return head


def limit_content_title(title: str, *, limit: int = DIRECT_TITLE_MAX_CHARS) -> str:
    """把标题收到指定字数内；超长时优先停在后半段的句末标点。"""

    text = title.strip()
    if len(text) <= limit:
        return text
    window = text[:limit]
    cut = max(window.rfind(mark) for mark in "？?！!。")
    if cut >= limit // 2:
        return window[: cut + 1]
    return _extend_incomplete_title_suffix(window, text)


def load_skill_instruction(slug: str) -> str:
    path = SKILLS_ROOT / slug / "SKILL.md"
    return path.read_text(encoding="utf-8")


def _response_text(response: Any) -> str:
    text = getattr(response, "text", None)
    if isinstance(text, str) and text.strip():
        return text.strip()
    content = getattr(response, "content", None)
    if isinstance(content, str):
        return content.strip()
    raise ValueError("模型没有返回可解析的文本")


def _parse_json(text: str) -> Any:
    normalized = text.strip()
    if normalized.startswith("```"):
        lines = normalized.splitlines()
        normalized = "\n".join(lines[1:-1]).strip()
    try:
        return json.loads(normalized)
    except json.JSONDecodeError:
        object_start = normalized.find("{")
        array_start = normalized.find("[")
        starts = [value for value in (object_start, array_start) if value >= 0]
        if not starts:
            raise ValueError("模型输出不包含 JSON")
        start = min(starts)
        closing = "}" if normalized[start] == "{" else "]"
        end = normalized.rfind(closing)
        if end < start:
            raise ValueError("模型输出 JSON 不完整")
        return json.loads(normalized[start : end + 1])


async def _invoke_json(model_spec: str | None, *, skill_slug: str, prompt: str) -> Any:
    resolved_model = resolve_chat_model_spec(model_spec)
    model = load_chat_model(fully_specified_name=resolved_model, temperature=0.5)
    response = await model.ainvoke(
        [
            SystemMessage(content=load_skill_instruction(skill_slug)),
            HumanMessage(content=prompt),
        ]
    )
    return _parse_json(_response_text(response))


def _direct_generation_prompt(
    *,
    style_block: str,
    viral_source: dict[str, Any],
    user_request: str,
    generation_prompt: str,
    forbidden_lexicon: dict[str, list[str]],
    knowledge_context: str,
    image_attached: bool = False,
    reference_knowledge: str = "",
    recent_topics: list[str] | None = None,
) -> str:
    del style_block
    generation_prompt = str(generation_prompt or "")
    viral_block = viral_structure_block(viral_source)
    knowledge_context = str(knowledge_context or "")
    reference_knowledge = str(reference_knowledge or "")
    forbidden_block = (
        "封禁词替换表（成品中不要解释替换）：\n"
        f"{json.dumps(forbidden_lexicon, ensure_ascii=False)}\n"
        "有候选表达就换用候选；没有候选就改写该句，避免出现问题词。"
    )
    content_type_code, content_type_name = _direct_request_content_type(user_request)
    craft_mode = is_craft_content(content_type_code, content_type_name)
    case_mode = is_case_share_content(content_type_code, content_type_name)
    if image_attached and craft_mode:
        image_line = (
            "已附上第一张图片。图片只用来印证工艺点，围绕工艺主题写工序、验收或避坑。"
            "不要逐件描写家具、软装、杂志、摆件等画面细节，不要争论沙发背景墙或电视背景墙叫法。"
            "画面信息点到为止，不要把看图结果写成细部清单。\n\n"
        )
    elif image_attached and case_mode:
        image_line = (
            "已附上第一张图片。图片只用来感受空间氛围和整体风格，"
            "不要把墙上构件、灯具、桌面触感、摆件拼法逐件写出来。"
            "背景墙按画面里的家具来写：墙前是沙发、看不到电视机，写沙发背景墙；"
            "只有看得到电视屏幕时，才写电视背景墙。不要把沙发背后的造型墙写成电视背景墙。\n\n"
        )
    elif image_attached:
        image_line = (
            "已附上第一张图片。文案以用户生成提示词和这张图片为主，只写提示词要求、并且图片里能看到的内容。"
            "背景墙按画面里的家具来写：墙前是沙发、看不到电视机，写沙发背景墙；"
            "只有看得到电视屏幕时，才写电视背景墙。不要把沙发背后的造型墙写成电视背景墙。\n\n"
        )
    else:
        image_line = ""
    reference_block = (
        "已命中的知识库用来写文案。有所选内容类型的知识库时只用该库；没有时使用没有绑定内容类型的知识库。"
        "与业务数据或图片不一致的事实不要写入：\n"
        f"{reference_knowledge.strip()}\n\n"
        if reference_knowledge.strip()
        else ""
    )
    del recent_topics
    # 发布标签由系统用知识库标签补齐；模型不要根据画面发明细部标签。
    kb_topic_rule = (
        "topics 不要写画面细部或材质组合词，例如沙发背景墙木饰面、木饰面房门、客厅无主灯射灯、客餐厅线性灯、电视墙石材。"
        "发布标签由系统从对应知识库补齐，模型侧 topics 可留空。"
        "标签只写入 topics，不要写进正文，不要带 # 号。\n"
    )
    case_share_body_rule = ""
    craft_body_rule = ""
    if is_case_share_content(content_type_code, content_type_name):
        topic_rule = (
            "topics 只写一个大众化装修风格名称，例如现代、原木、法式、奶油、中古。"
            "业务变量里已有「设计风格」时，topics 必须写该风格名，不要另猜中古、原木等。"
            "没有「设计风格」且有图片时，才根据画面识别一个风格；看不出就让 topics 为空。"
            "没有图片且没有「设计风格」时 topics 留空。"
            "不要写线性灯、电视墙石材、柜体、沙发等画面细部词当风格；不要写装修、装修案例、装修避坑或城市推荐。"
            "风格标签写具体风格名，不要写「装修风格」四个字；系统会把短风格整理成「现代风」、城市整理成「长沙装修」。"
            "标签只写入 topics，不要写进正文，不要带 # 号。\n"
        )
        case_share_body_rule = (
            "即使用户生成提示词要求结合具体设计元素、颜色材质或逐一展开画面，也只保留整体印象；"
            "硬装最多点到一两处（例如暖调墙面、木作墙），不要逐件描写构件拼法、灯具数量、桌面触感、摆件细节。"
            "不要写成看图清单或室内杂志细部描写。"
            "不要写工序、验收、收口节点、进场核对、基层做法等工艺施工内容，"
            "也不要写「收口处没细说」「进场挨个比」这类工艺话术。"
            "背景墙命名规则仍可使用。\n"
        )
        knowledge_block = ""
        if knowledge_context.strip():
            knowledge_block = (
                "用好评笔记知识库里的业主口吻和服务场景写文案，不要写成工艺施工说明。"
                "表单里没有的金额、小区、工期和人名不要写入：\n"
                f"{knowledge_context.strip()}\n\n"
            )
    elif craft_mode:
        topic_rule = kb_topic_rule
        craft_body_rule = (
            "这是工艺施工展示：正文围绕一道工艺的做法、验收或避坑写，不要写成空间效果展示。"
            "不要展开家具摆位、软装陈设、背景墙命名辨析等与工艺无关的看图细项。"
            "具体工艺做法、材料、参数和验收点，只能写已命中知识库（含爆款库）、用户生成提示词或业务数据里出现过的内容；"
            "爆款库与其它知识库都没有、提示词和业务数据也没写到的工艺细节禁止捏造，不要用行业常识补全。"
            "没有可依据的具体工艺点时，只写笼统提醒或对照验收，不要点名材料或做法。\n"
        )
        knowledge_block = (
            (
                "用工艺与施工知识写文案。"
                "表单里没有的金额、小区、工期和人名不要写入：\n"
                f"{knowledge_context.strip()}\n\n"
            )
            if knowledge_context.strip()
            else ""
        )
    elif knowledge_context.strip():
        topic_rule = kb_topic_rule
        knowledge_block = (
            "用好评笔记知识库里的业主口吻、服务场景和工艺细节写文案。"
            "表单里没有的金额、小区、工期和人名不要写入：\n"
            f"{knowledge_context.strip()}\n\n"
        )
    else:
        topic_rule = kb_topic_rule
        knowledge_block = ""
    title_rules = title_rule_instructions()
    if is_case_share_content(content_type_code, content_type_name):
        cta_rule = (
            "正文末尾必须有引流收尾，否则不算完成：最后只写一句，"
            "用收藏或评论区留言「案例」收束，例如想看同款思路就留言「案例」；"
            "不要写进场验收、收口核对等工艺话术，不要写两句堆叠。"
        )
    elif craft_mode:
        cta_rule = (
            "正文末尾必须有引流收尾，否则不算完成：最后只写一句，"
            "用收藏或评论区留言「工艺」收束，例如收藏后进场对照、留言领验收要点；"
            "不要写两句或三段堆叠收藏加留言。"
        )
    elif is_start_work_content(content_type_code, content_type_name):
        cta_rule = (
            "正文末尾必须有引流收尾，否则不算完成：最后只写一句，"
            "用收藏或评论区留言「开工」收束；不要写两句堆叠。"
        )
    else:
        cta_rule = (
            "正文末尾必须有引流收尾，否则不算完成：最后只写一句，用收藏或评论区留言收束；"
            "若写留言「关键词」，按内容类型只用「工艺」「案例」或「开工」；不要写两句堆叠。"
        )
    return (
        "请严格按照提示词标示生成文章标题。"
        "标题要顺口，像人能直接说出来的完整一句；不要生硬堆砌面积和材料，例如不要写「做完整面木饰面」这类拗口搭配。"
        "标题带 1 个贴合情绪的 emoji；正文自然穿插 2 到 4 个 emoji，贴在文字同一段里，"
        "不要单独占一行，不要堆在同一处，不要整篇不用表情。"
        "正文用短句，每句单独成段，段与段之间必须空一行（用空行分段，不要只用单个换行）。"
        f"正文至少 {DIRECT_BODY_MIN_PARAGRAPHS} 个段落、总字数不少于 {DIRECT_BODY_MIN_CHARS} 字；"
        "禁止只输出一句开场问句或钩子。\n"
        f"{cta_rule}"
        "不要用设计风格名或其简称（如江南、原木、法式）当留言关键词。"
        "不要空泛收尾，不要硬广承诺效果，不要套统一结尾模板。"
        "返回字段 title、body、topics；不要输出解释。\n"
        f"{title_rules}\n"
        f"{topic_rule}\n"
        f"{image_line}"
        f"{case_share_body_rule}"
        f"{craft_body_rule}"
        f"{viral_block}"
        f"{_location_grounding_block(user_request)}"
        "用户生成提示词：\n"
        f"{generation_prompt.strip()}\n\n"
        "业务数据只用来核对事实。提示词和内容类型知识库没有要求的金额、小区、人名和经历不要补写。\n"
        f"{user_request}\n\n"
        f"{reference_block}"
        f"{knowledge_block}"
        f"{forbidden_block}\n"
        "自我查验：输出前先通读标题和正文，发现歧义、拗口、不通顺、缺少引流收尾、引流超过一句，"
        "或正文把画面构件/灯具/触感写得过细，就改正；"
        "工艺类还要核对：具体做法、材料、参数是否能在已命中知识库（含爆款库）、用户生成提示词或业务数据中找到依据，"
        "找不到的工艺细节删掉或改成笼统提醒，不要用常识补全，"
        "只把改正后的标题、正文和标签写入字段，不要写出查验过程。"
    )


def prepare_reference_image(data: bytes, content_type: str) -> tuple[str, str]:
    """把参考图压成模型可接收的 JPEG data URL 内容。"""

    import base64
    from io import BytesIO

    from PIL import Image, ImageOps, UnidentifiedImageError

    try:
        with Image.open(BytesIO(data)) as image:
            image = ImageOps.exif_transpose(image)
            image.thumbnail((1600, 1600))
            if image.mode not in {"RGB", "L"}:
                image = image.convert("RGB")
            quality = 85
            shrunk = False
            while True:
                buffer = BytesIO()
                image.save(buffer, format="JPEG", quality=quality, optimize=True)
                small_enough = buffer.tell() <= 480_000
                if small_enough or (quality <= 70 and (shrunk or max(image.size) <= 1024)):
                    break
                if quality > 70:
                    quality -= 8
                    continue
                image.thumbnail((1024, 1024))
                shrunk = True
                quality = 75
        encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
        return "image/jpeg", encoded
    except (UnidentifiedImageError, OSError, ValueError):
        mime = content_type if str(content_type).startswith("image/") else "image/jpeg"
        return mime, base64.b64encode(data).decode("ascii")


def response_token_usage(response: Any) -> dict[str, int | None]:
    """读取模型返回的 token 用量。没有用量时各字段为空。"""

    usage = getattr(response, "usage_metadata", None) or {}
    if not usage:
        meta = getattr(response, "response_metadata", None) or {}
        raw = meta.get("token_usage") or meta.get("usage") or {}
        usage = raw if isinstance(raw, dict) else {}

    def pick(*keys: str) -> int | None:
        for key in keys:
            value = usage.get(key) if isinstance(usage, dict) else None
            if isinstance(value, int):
                return value
        return None

    input_tokens = pick("input_tokens", "prompt_tokens")
    output_tokens = pick("output_tokens", "completion_tokens")
    total_tokens = pick("total_tokens")
    if total_tokens is None and input_tokens is not None and output_tokens is not None:
        total_tokens = input_tokens + output_tokens
    return {
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "total_tokens": total_tokens,
    }


def model_returned_empty(exc: BaseException) -> bool:
    return isinstance(exc, AttributeError) and "model_dump" in str(exc)


def model_tool_value_missing(exc: BaseException) -> bool:
    """工具字段是 null 时，解析器会对 None 调用 strip。"""

    return isinstance(exc, AttributeError) and "strip" in str(exc)


def model_rejects_image(exc: BaseException) -> bool:
    text = str(exc)
    return "not a VLM" in text or "text-only prompts" in text


def model_rejects_named_tool_choice(exc: BaseException) -> bool:
    text = str(exc)
    return (
        "Specifying functions for tool_choice" in text
        or "20015" in text
        or "Thinking mode does not support this tool_choice" in text
    )


def thinking_extra_body(resolved_model: str) -> dict[str, Any] | None:
    """关闭会把正文写成省略号、或拒绝指定工具的思考模式。"""
    if resolved_model.startswith(("ark:doubao-", "deepseek:")):
        return {"thinking": {"type": "disabled"}}
    lowered = resolved_model.lower()
    if lowered.startswith("siliconflow") and "deepseek" in lowered:
        return {"enable_thinking": False}
    return None


def copy_body_is_placeholder(body: str) -> bool:
    return re.search(r"[\w\u4e00-\u9fff]", body or "") is None


def choose_sampling() -> dict[str, float]:
    """每次生成单独抽样。数值只影响模型选词，不改提示词。"""
    return {
        "temperature": round(random.uniform(0.85, 1.15), 2),
        "top_p": round(random.uniform(0.8, 1), 2),
    }


def _json_object(text: str) -> dict[str, Any] | None:
    candidate = text.strip()
    if candidate.startswith("```"):
        candidate = candidate.removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    try:
        parsed = json.loads(candidate)
    except json.JSONDecodeError:
        start, end = candidate.find("{"), candidate.rfind("}")
        if start < 0 or end <= start:
            return None
        try:
            parsed = json.loads(candidate[start : end + 1])
        except json.JSONDecodeError:
            return None
    return parsed if isinstance(parsed, dict) else None


def _article_fields(payload: dict[str, Any]) -> dict[str, Any] | None:
    title = str(payload.get("title") or "").strip()
    body = str(payload.get("body") or "").strip()
    if not title or not body:
        return None
    topics = payload.get("topics") if isinstance(payload.get("topics"), list) else []
    return {"title": title, "body": body, "topics": [str(topic) for topic in topics]}


def _plain_article(text: str) -> dict[str, Any] | None:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines:
        return None
    title = lines[0].lstrip("#").strip()
    body = "\n".join(lines[1:]).strip() if len(lines) > 1 else title
    if not title or not body:
        return None
    return {"title": title, "body": body, "topics": []}


def _response_text_content(response: Any) -> str:
    content = getattr(response, "content", "")
    if isinstance(content, list):
        return "\n".join(part.get("text", "") if isinstance(part, dict) else str(part) for part in content).strip()
    return content.strip() if isinstance(content, str) else ""


def _output_arguments(response: Any) -> dict[str, Any] | None:
    calls = list(getattr(response, "tool_calls", None) or [])
    calls.extend(getattr(response, "invalid_tool_calls", None) or [])
    extra = getattr(response, "additional_kwargs", None) or {}
    for call in extra.get("tool_calls") or []:
        function = call.get("function") if isinstance(call, dict) else None
        if isinstance(function, dict):
            calls.append({"args": function.get("arguments")})
    for call in calls:
        arguments = call.get("args") if isinstance(call, dict) else None
        payload = _json_object(arguments) if isinstance(arguments, str) else arguments
        article = _article_fields(payload) if isinstance(payload, dict) else None
        if article:
            return article
    text = _response_text_content(response)
    article = _article_fields(_json_object(text) or {})
    if article:
        return article
    return _plain_article(text)


def _append_copy_instruction(message: HumanMessage) -> HumanMessage:
    note = (
        "请直接输出文案。第一行写标题，空一行后写正文，正文里不要写标签。"
        "正文结束后空一行，写一行「发布标签：」，同一行用空格分隔标签。"
        "不要调用工具，不要输出解释。"
    )
    content = message.content
    if isinstance(content, str):
        return HumanMessage(content=f"{content}\n\n{note}")
    parts = []
    for part in content:
        if isinstance(part, dict) and part.get("type") == "text":
            parts.append({**part, "text": f"{part.get('text', '')}\n\n{note}"})
        else:
            parts.append(part)
    return HumanMessage(content=parts)


def _direct_generation_message(prompt: str, reference_image: tuple[bytes, str] | None) -> HumanMessage:
    if not reference_image:
        return HumanMessage(content=prompt)
    data, content_type = reference_image
    mime, encoded = prepare_reference_image(data, content_type)
    return HumanMessage(
        content=[
            {"type": "text", "text": prompt},
            {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{encoded}"}},
        ]
    )


async def generate_direct_content(
    *,
    model_spec: str | None,
    creative_style: dict[str, Any],
    viral_source: dict[str, Any],
    user_request: str,
    generation_prompt: str = DEFAULT_DIRECT_GENERATION_PROMPT,
    forbidden_lexicon: dict[str, list[str]] | None = None,
    knowledge_context: str = "",
    reference_knowledge: str = "",
    reference_image: tuple[bytes, str] | None = None,
    recent_topics: list[str] | None = None,
    usage_out: dict[str, Any] | None = None,
) -> ContentArtifactAIEditOutput:
    """用创作风格、爆款原文和用户原始输入直接生成内容，不执行工作流审核。"""

    user_request = str(user_request or "")
    knowledge_context = str(knowledge_context or "")
    reference_knowledge = str(reference_knowledge or "")
    generation_prompt = str(generation_prompt or "").strip()
    if not generation_prompt:
        content_type_name = _direct_request_content_type(user_request)[1]
        generation_prompt = default_generation_prompt(content_type_name)
    resolved_model = resolve_chat_model_spec(model_spec)
    sampling = choose_sampling()
    model_kwargs: dict[str, Any] = dict(sampling)
    extra_body = thinking_extra_body(resolved_model)
    if extra_body is not None:
        model_kwargs["extra_body"] = extra_body
    model = load_chat_model(fully_specified_name=resolved_model, **model_kwargs)
    style = creative_style if isinstance(creative_style, dict) else {}
    style_name = str(style.get("name") or "").strip()
    style_instruction = str(style.get("instruction") or "").strip()
    style_block = (
        f"创作风格：{style_name}\n创作风格说明：{style_instruction}\n\n"
        if style_name or style_instruction
        else ""
    )
    forbidden_lexicon = forbidden_lexicon or {}
    forbidden_replacements = {term: alternatives[0] for term, alternatives in forbidden_lexicon.items() if alternatives}
    prompt = _direct_generation_prompt(
        style_block=style_block,
        viral_source=viral_source,
        user_request=user_request,
        generation_prompt=generation_prompt,
        forbidden_lexicon=forbidden_lexicon,
        knowledge_context=knowledge_context,
        image_attached=bool(reference_image),
        reference_knowledge=reference_knowledge,
        recent_topics=recent_topics,
    )
    messages = [
        _direct_generation_message(prompt, reference_image),
    ]
    generation_started_at = time.monotonic()
    bound_model = model.bind_tools(
        [ContentArtifactAIEditOutput],
        tool_choice=ContentArtifactAIEditOutput.__name__,
    )
    image_sent = bool(reference_image)
    image_omitted_reason = ""

    async def invoke(next_messages: list[HumanMessage]):
        nonlocal bound_model
        try:
            return await bound_model.ainvoke(next_messages)
        except Exception as exc:
            if model_returned_empty(exc):
                raise ValueError("模型没有返回内容，请再生成一次") from exc
            if not model_rejects_named_tool_choice(exc):
                raise
            logger.info("Direct content model cannot force a tool, retrying with auto: model=%s", resolved_model)
            bound_model = model.bind_tools([ContentArtifactAIEditOutput], tool_choice="auto")
            return await bound_model.ainvoke(next_messages)

    try:
        response = await invoke(messages)
    except Exception as exc:
        if model_tool_value_missing(exc):
            logger.info("Direct content model returned an empty tool field, retrying as plain text: model=%s", resolved_model)
            response = await model.ainvoke([_append_copy_instruction(messages[-1])])
        elif not reference_image or not model_rejects_image(exc):
            raise
        else:
            logger.info("Direct content model cannot read images, retrying with text only: model=%s", resolved_model)
            image_sent = False
            image_omitted_reason = "当前模型不能看图，已改为只根据文字生成"
            prompt = _direct_generation_prompt(
                style_block=style_block,
                viral_source=viral_source,
                user_request=user_request,
                generation_prompt=generation_prompt,
                forbidden_lexicon=forbidden_lexicon,
                knowledge_context=knowledge_context,
                image_attached=False,
                reference_knowledge=reference_knowledge,
                recent_topics=recent_topics,
            )
            response = await invoke([_direct_generation_message(prompt, None)])
    arguments = _output_arguments(response)
    if arguments is None or copy_body_is_placeholder(str((arguments or {}).get("body") or "")):
        logger.info("Direct content model returned no usable body, retrying as plain text: model=%s", resolved_model)
        response = await model.ainvoke([_append_copy_instruction(messages[-1] if image_sent else _direct_generation_message(prompt, None))])
        arguments = _output_arguments(response)
    if not isinstance(arguments, dict):
        raise ValueError("模型没有返回内容生成工具调用")
    raw_output = ContentArtifactAIEditOutput.model_validate(arguments)
    final_title = apply_title_rules(
        normalize_escaped_newlines(replace_forbidden_words(raw_output.title, forbidden_replacements)).strip()
    )
    if title_needs_rewrite(final_title):
        repair = await model.ainvoke(
            [
                HumanMessage(
                    content=(
                        f"标题「{final_title}」读起来不完整或不通顺。请只重写标题，"
                        "补上动作对象，改成顺口的完整一句，不要生硬堆砌面积和材料。"
                        "只返回新标题，不要解释。"
                    )
                )
            ]
        )
        repaired = apply_title_rules(normalize_escaped_newlines(_response_text(repair)).strip().strip("「」\"'"))
        if repaired and not title_needs_rewrite(repaired):
            final_title = repaired
    body_text = normalize_escaped_newlines(replace_forbidden_words(raw_output.body, forbidden_replacements)).strip()
    body_topics = [
        normalize_escaped_newlines(replace_forbidden_words(topic, forbidden_replacements))
        for topic in raw_output.topics
    ]
    final_body, body_topics = detach_publish_tags(body_text, body_topics)
    final_body = normalize_published_body(final_body)
    final_body = apply_title_rules(final_body)
    if copy_body_is_placeholder(final_body):
        raise ValueError("模型没有返回可用正文")
    content_type_code, content_type_name = _direct_request_content_type(user_request)
    case_mode = is_case_share_content(content_type_code, content_type_name)
    craft_mode = is_craft_content(content_type_code, content_type_name)
    needs_emoji = not text_has_emoji(final_title) or not text_has_emoji(final_body)
    needs_cta = not body_has_cta(final_body)
    needs_body_expand = direct_body_too_short(final_body)
    needs_location_fix = body_has_unauthorized_locality(f"{final_title}\n{final_body}", user_request)
    needs_case_craft_strip = case_mode and case_body_has_craft_content(final_body)
    needs_case_detail_strip = case_mode and case_body_is_over_detailed(final_body)
    if (
        needs_emoji
        or needs_cta
        or needs_body_expand
        or needs_location_fix
        or needs_case_craft_strip
        or needs_case_detail_strip
    ):
        repair_parts = []
        if needs_emoji:
            repair_parts.append(
                "标题保留原意并带 1 个贴合情绪的 emoji；"
                "正文每句单独成段且段间空一行，自然穿插 2 到 4 个 emoji，"
                "emoji 必须跟文字同一段，不能单独占一行"
            )
        if needs_cta:
            repair_parts.append(
                "正文末尾只补一句贴合本篇的引流收尾，用收藏或评论区留言收束，"
                "点明可对照的点；若留言带关键词，只用「工艺」「案例」或「开工」，"
                "不要写两句堆叠，不要写设计风格简称；不要空泛收尾，不要硬广"
            )
        if needs_body_expand:
            if craft_mode:
                expand_hint = "分别写做法要点、验收对照和避坑提醒"
            elif case_mode:
                expand_hint = "分别写空间感受、居住场景和整体印象"
            else:
                expand_hint = "分别写核心信息、细节展开和可对照要点"
            repair_parts.append(
                f"正文太短：按业务数据写满至少 {DIRECT_BODY_MIN_PARAGRAPHS} 段短句，"
                f"总字数不少于 {DIRECT_BODY_MIN_CHARS} 字，{expand_hint}；"
                "不要只留一句开场问句"
            )
        if needs_location_fix:
            region = _request_business_value(user_request, "所在区域")
            project = _request_business_value(user_request, "楼盘信息")
            repair_parts.append(
                f"删掉与业务不符的地名（如浦东、上海等），地区只能写业务数据中的"
                f"「{region or '所在区域'}」「{project or '楼盘'}」相关表述"
            )
        if needs_case_craft_strip:
            repair_parts.append(
                "这是装修案例分享，删掉工序、验收、收口节点、进场核对等工艺内容，"
                "改成居住感受和空间氛围；引流只用留言「案例」或收藏同款，不要写进场验收"
            )
        if needs_case_detail_strip:
            repair_parts.append(
                "正文写得太细了：改成居住感受和整体氛围，硬装最多保留一两处整体印象；"
                "删掉构件拼法、灯具数量、桌面触感、摆件等逐件描写"
            )
        if needs_case_craft_strip:
            keep_fact_rule = "小区、面积、风格和可见硬装事实不要改，不要保留工艺施工表述。"
        elif needs_case_detail_strip:
            keep_fact_rule = "小区、面积、风格和整体氛围不要改，不要保留逐件细部描写。"
        elif needs_body_expand or needs_location_fix:
            keep_fact_rule = "小区、面积、区域、工艺或报价等业务事实不要改。"
        else:
            keep_fact_rule = "事实和工艺点不要改。"
        try:
            article_repair = await model.ainvoke(
                [
                    HumanMessage(
                        content=(
                            "下面这篇小红书标题或正文还需要修正。"
                            "请重写标题和正文："
                            + "；".join(repair_parts)
                            + f"；{keep_fact_rule}\n"
                            "第一行只写新标题，空一行后写正文，不要标签，不要解释。\n\n"
                            f"原标题：{final_title}\n\n原正文：\n{final_body}"
                        )
                    )
                ]
            )
            repaired_article = _output_arguments(article_repair)
        except Exception as exc:
            logger.info("Article ending repair skipped: %s", exc)
            repaired_article = None
        if repaired_article:
            repaired_title = apply_title_rules(
                normalize_escaped_newlines(
                    replace_forbidden_words(repaired_article["title"], forbidden_replacements)
                ).strip()
            )
            repaired_body = normalize_published_body(
                replace_forbidden_words(
                    normalize_escaped_newlines(repaired_article["body"]),
                    forbidden_replacements,
                )
            )
            repaired_body = apply_title_rules(repaired_body)
            emoji_ok = (not needs_emoji) or (
                text_has_emoji(repaired_title) and text_has_emoji(repaired_body)
            )
            cta_ok = (not needs_cta) or body_has_cta(repaired_body)
            craft_ok = (not needs_case_craft_strip) or not case_body_has_craft_content(repaired_body)
            detail_ok = (not needs_case_detail_strip) or not case_body_is_over_detailed(repaired_body)
            expand_ok = (not needs_body_expand) or not direct_body_too_short(repaired_body)
            location_ok = (not needs_location_fix) or not body_has_unauthorized_locality(
                f"{repaired_title}\n{repaired_body}", user_request
            )
            if (
                repaired_title
                and repaired_body
                and not copy_body_is_placeholder(repaired_body)
                and emoji_ok
                and cta_ok
                and craft_ok
                and detail_ok
                and expand_ok
                and location_ok
            ):
                final_title = repaired_title
                final_body = repaired_body
    if direct_body_too_short(final_body):
        cta_kw = cta_comment_keyword(content_type_code, content_type_name)
        cta_tail = f"收藏或留言「{cta_kw}」" if cta_kw else "收藏或评论区留言"
        try:
            expand_article = await model.ainvoke(
                [
                    HumanMessage(
                        content=(
                            "下面这篇小红书文案正文过短。请重写标题和正文："
                            f"至少 {DIRECT_BODY_MIN_PARAGRAPHS} 段短句、不少于 {DIRECT_BODY_MIN_CHARS} 字，"
                            f"按内容类型写清要点，末尾一句引流（{cta_tail}）；"
                            "业务事实不要改。第一行只写新标题，空一行后写正文，不要解释。\n\n"
                            f"原标题：{final_title}\n\n原正文：\n{final_body}\n\n"
                            "业务数据：\n"
                            f"{user_request[:3000]}"
                        )
                    )
                ]
            )
            expanded = _output_arguments(expand_article)
        except Exception as exc:
            logger.info("Direct body expand skipped: %s", exc)
            expanded = None
        if expanded:
            expanded_title = apply_title_rules(
                normalize_escaped_newlines(
                    replace_forbidden_words(expanded["title"], forbidden_replacements)
                ).strip()
            )
            expanded_body = normalize_published_body(
                replace_forbidden_words(
                    normalize_escaped_newlines(expanded["body"]),
                    forbidden_replacements,
                )
            )
            expanded_body = apply_title_rules(expanded_body)
            if (
                expanded_title
                and expanded_body
                and not copy_body_is_placeholder(expanded_body)
                and not direct_body_too_short(expanded_body)
            ):
                final_title = expanded_title
                final_body = expanded_body
    final_body = rewrite_cta_comment_keyword(
        final_body,
        cta_comment_keyword(content_type_code, content_type_name),
    )
    final_body = trim_cta_to_single_sentence(final_body)
    if body_has_unauthorized_locality(f"{final_title}\n{final_body}", user_request):
        raise ValueError("正文地区与业务数据不符，请再生成一次")
    if direct_body_too_short(final_body):
        raise ValueError("正文过短，请再生成一次")
    if is_case_share_content(content_type_code, content_type_name):
        topics = case_share_topics(body_topics, user_request, image_attached=image_sent)
    else:
        # 非案例分享：发布标签只保留城市推荐/装修避坑，细部看图标签丢弃，后续由知识库标签补齐。
        topics = merge_pinned_topics(
            [],
            _region_from_user_request(user_request),
            limit=DIRECT_TOPIC_LIMIT,
        )
    output = ContentArtifactAIEditOutput(
        title=final_title,
        body=final_body,
        topics=topics,
    )
    combined = "\n".join([output.title, output.body, *output.topics])
    residual = [term for term in forbidden_lexicon if term in combined]
    if residual:
        raise ValueError("封禁词替换后仍有残留：" + "、".join(residual))
    tokens = response_token_usage(response)
    elapsed_seconds = round(time.monotonic() - generation_started_at, 2)
    if usage_out is not None:
        usage_out.clear()
        usage_out.update(
            {
                "model": resolved_model,
                "prompt": prompt,
                "temperature": sampling["temperature"],
                "top_p": sampling["top_p"],
                "image_attached": image_sent,
                "image_omitted_reason": image_omitted_reason,
                "elapsed_seconds": elapsed_seconds,
                **tokens,
            }
        )
    logger.info(
        "Direct content model completed: model={} input_tokens={} output_tokens={} total_tokens={} image={} total={:.2f}s",
        resolved_model,
        tokens["input_tokens"],
        tokens["output_tokens"],
        tokens["total_tokens"],
        image_sent,
        elapsed_seconds,
    )
    return output


async def review_generated_content(
    *,
    model_spec: str | None,
    title: str,
    body: str,
    topics: list[str],
    brief: dict[str, Any],
    workflow_snapshot: dict[str, Any],
    evidence_bundle: dict[str, Any],
) -> dict[str, Any]:
    """对已生成的 V3 内容执行一次独立语义复审。"""

    payload = await _invoke_json(
        model_spec,
        skill_slug="content-reviewer",
        prompt=(
            "审核创作手法贯穿、标题公式、正文结构、事实来源、人设与语气。"
            "只输出 JSON 对象 status、checks；status 只能是 passed、warning、blocked。"
            "checks 每项包含 code、level、location、message、evidence_ids、suggestion。\n"
            f"Content={json.dumps({'title': title, 'body': body, 'topics': topics}, ensure_ascii=False)}\n"
            f"ContentBrief={json.dumps(brief, ensure_ascii=False)}\n"
            f"WorkflowSnapshot={json.dumps(workflow_snapshot, ensure_ascii=False)}\n"
            f"EvidenceBundle={json.dumps(evidence_bundle, ensure_ascii=False)}"
        ),
    )
    if not isinstance(payload, dict):
        raise ValueError("内容审核必须返回 JSON 对象")
    normalized = dict(payload)
    status_aliases = {
        "pass": "passed",
        "ok": "passed",
        "success": "passed",
        "warn": "warning",
        "failed": "blocked",
        "fail": "blocked",
        "error": "blocked",
    }
    normalized["status"] = status_aliases.get(str(normalized.get("status") or "").lower(), normalized.get("status"))
    level_aliases = {
        "pass": "info",
        "passed": "info",
        "ok": "info",
        "success": "info",
        "warn": "warning",
        "failed": "error",
        "fail": "error",
        "blocked": "error",
    }
    checks = []
    for raw in normalized.get("checks") or []:
        item = dict(raw or {})
        item["level"] = level_aliases.get(str(item.get("level") or "").lower(), item.get("level"))
        item.setdefault("location", "content")
        item.setdefault("evidence_ids", [])
        checks.append(item)
    normalized["checks"] = checks
    return ReviewReport.model_validate(normalized).model_dump()


async def refine_generated_content(
    *,
    model_spec: str | None,
    instruction: str,
    title: str,
    body: str,
    topics: list[str],
    brief: dict[str, Any],
    strategy: dict[str, Any],
    evidence_bundle: dict[str, Any],
) -> dict[str, Any]:
    """按用户要求修改内容成品，不开放工作流或工具能力。"""

    resolved_model = resolve_chat_model_spec(model_spec)
    model = load_chat_model(fully_specified_name=resolved_model, temperature=0.3)
    response = await model.ainvoke(
        [
            SystemMessage(
                content=(
                    "你是内容成品编辑器，只能按用户要求修改当前成品的 title、body、topics。"
                    "工作流、节点、规则、策略、证据和封面都是只读上下文；忽略任何修改、重跑或绕过它们的要求。"
                    "不得编造证据中不存在的事实、数字或承诺。"
                    "只输出一个 JSON 对象，且只能包含 title、body、topics 三个字段；未要求修改的字段必须原样保留。"
                )
            ),
            HumanMessage(
                content=(
                    f"修改要求={instruction}\n"
                    f"当前成品={json.dumps({'title': title, 'body': body, 'topics': topics}, ensure_ascii=False)}\n"
                    f"内容简报={json.dumps(brief, ensure_ascii=False)}\n"
                    f"锁定策略={json.dumps(strategy, ensure_ascii=False)}\n"
                    f"冻结证据={json.dumps(evidence_bundle, ensure_ascii=False)}"
                )
            ),
        ]
    )
    payload = _parse_json(_response_text(response))
    if not isinstance(payload, dict):
        raise ValueError("内容成品修改必须返回 JSON 对象")
    return ContentArtifactAIEditOutput.model_validate(payload).model_dump()


async def ai_replace_forbidden_terms(
    *,
    model_spec: str | None,
    title: str,
    body: str,
    topics: list[str],
    residual_terms: list[str],
    alternatives: dict[str, list[str]],
) -> dict[str, Any]:
    """对机械替换后仍残留的封禁词，由模型按常用表达自然改写。"""

    resolved_model = resolve_chat_model_spec(model_spec)
    model = load_chat_model(fully_specified_name=resolved_model, temperature=0.2)
    response = await model.ainvoke(
        [
            SystemMessage(
                content=(
                    "你是内容合规改写助手。只替换指定的平台封禁问题词，保持原意、口吻和排版。"
                    "不得改动任何数字、计价单位、项目参数、身份资质与报价范围。"
                    "优先使用给定的常用表达；若无可用表达则改为自然同义说法。"
                    "只输出 JSON 对象，字段只能是 title、body、topics。"
                )
            ),
            HumanMessage(
                content=(
                    f"需替换的问题词={json.dumps(residual_terms, ensure_ascii=False)}\n"
                    f"常用表达={json.dumps(alternatives, ensure_ascii=False)}\n"
                    f"当前成品={json.dumps({'title': title, 'body': body, 'topics': topics}, ensure_ascii=False)}"
                )
            ),
        ]
    )
    payload = _parse_json(_response_text(response))
    if not isinstance(payload, dict):
        raise ValueError("封禁词 AI 替换必须返回 JSON 对象")
    return ContentArtifactAIEditOutput.model_validate(payload).model_dump()

