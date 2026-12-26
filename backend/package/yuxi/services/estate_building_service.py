from __future__ import annotations

import re
import uuid
from pathlib import Path
from typing import Any

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from yuxi.repositories.estate_building_repository import EstateBuildingRepository
from yuxi.services.estate_manager_business_plan_import import PROFILE_KEY as MANAGER_PLAN_PROFILE_KEY
from yuxi.services.estate_building_link_tab import (
    linkage_label,
    load_erp_codes_claimed_by_fang_links,
    normalize_link_tab,
)
from yuxi.services.estate_building_manager_contact import apply_estate_manager_contacts_to_api_buildings
from yuxi.services.estate_erp_units import apply_erp_unit_counts_to_api_buildings
from yuxi.services.estate_building_linked_erp import apply_linked_erp_fields_to_api_buildings
from yuxi.services.estate_households_display import apply_estate_households_display_to_api_buildings
from yuxi.services.estate_public_media import normalize_estate_building_api_dict
from yuxi.storage.postgres.models_business import User

DEFAULT_ESTATE_LIST_PAGE_SIZE = 20
MAX_ESTATE_LIST_PAGE_SIZE = 100

_CN_ROOM = {"一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6}
_ROOM_LABEL = {1: "一居", 2: "二居", 3: "三居", 4: "四居", 5: "五居", 6: "六居"}
_LABEL_TO_ROOMS = {label: rooms for rooms, label in _ROOM_LABEL.items()}
FLOOR_PLAN_ROOM_LABELS = frozenset(_LABEL_TO_ROOMS)


def floor_plan_rooms(title: str) -> tuple[int, str]:
    """从户型标题里取居室数。A3户型这类编号不算居室。"""
    match = re.search(r"(?:^|[^A-Za-z])([1-6一二两三四五六])\s*[居室房]", title or "")
    if not match:
        return 0, "户型"
    raw = match.group(1)
    rooms = int(raw) if raw.isdigit() else _CN_ROOM[raw]
    return rooms, _ROOM_LABEL.get(rooms, "户型")


def floor_plan_unit(
    *,
    index: int,
    title: str,
    image: str,
    layout: str = "",
    area: str = "",
) -> dict[str, Any]:
    name = (title or "").strip() or "户型图"
    layout_text = (layout or "").strip() or name
    rooms, label = floor_plan_rooms(layout_text)
    if rooms == 0 and layout_text != name:
        rooms, label = floor_plan_rooms(name)
    area_text = (area or "").strip()
    if area_text and "建面" not in area_text:
        area_text = area_text if "㎡" in area_text else f"{area_text}㎡"
        area_text = f"{area_text} (建面)"
    return {
        "id": f"fp-{index}",
        "rooms": rooms,
        "label": label,
        "title": name,
        "layout": layout_text,
        "area": area_text,
        "status": "户型图",
        "image": image,
    }


DEFAULT_ESTATE_BUILDINGS: tuple[dict[str, Any], ...] = (
    {
        "code": "L43011120712",
        "name": "建发玖洲和玺",
        "alias": "玖洲和玺",
        "district": "雨花区",
        "address": "东塘街道平阳南路与长托路交汇处东南",
        "company": "长沙芙蓉店",
        "creator": "张三",
        "design_units": 5,
        "building_units": 5,
        "completed_units": 5,
    },
    {
        "code": "L43010220709",
        "name": "中海·寰宇未来",
        "alias": "",
        "district": "岳麓区",
        "address": "梅溪湖路与近湖二路交汇处",
        "type": "精装",
        "company": "长沙河西店",
        "creator": "赵六",
        "developer": "中海地产集团有限公司",
        "design_units": 10,
        "building_units": 10,
        "completed_units": 10,
    },
)


class EstateBuildingCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    alias: str = Field(default="", max_length=120)
    code: str | None = Field(default=None, max_length=64)
    source: str = Field(default="ERP", max_length=32)
    province: str = Field(default="湖南省", max_length=32)
    city: str = Field(default="长沙市", max_length=32)
    district: str = Field(default="", max_length=32)
    address: str = Field(default="", max_length=255)
    attr: str = Field(default="重点楼盘", max_length=32)
    type: str = Field(default="毛坯", max_length=32)
    company: str = Field(default="", max_length=80)
    creator: str = Field(default="", max_length=80)
    developer: str = Field(default="", max_length=120)
    propertyCompany: str = Field(default="暂无资料", max_length=120)
    pricePerSqm: str = Field(default="8500", max_length=32)
    designUnits: int = Field(default=0, ge=0)
    buildingUnits: int | None = Field(default=None, ge=0)
    completedUnits: int | None = Field(default=None, ge=0)
    enabled: bool = True


ATTR_KEY_BUILDING = "重点楼盘"
ATTR_NORMAL_BUILDING = "普通楼盘"
_PATCHABLE_ATTRS = frozenset({ATTR_KEY_BUILDING, ATTR_NORMAL_BUILDING, "现盘", "期盘"})


class EstateBuildingPatch(BaseModel):
    attr: str | None = Field(default=None, max_length=32)
    enabled: bool | None = None


class EstateBuildingManagerPatch(BaseModel):
    estate_manager: str = Field(default="", max_length=80, alias="estateManager")

    model_config = {"populate_by_name": True}


def apply_estate_manager_to_profile(profile: dict[str, Any] | None, estate_manager: str) -> dict[str, Any]:
    name = _text(estate_manager, field="楼盘经理", max_length=80)
    next_profile = dict(profile or {})
    plan = dict(next_profile.get(MANAGER_PLAN_PROFILE_KEY) or {})
    plan["estateManager"] = name
    next_profile[MANAGER_PLAN_PROFILE_KEY] = plan
    return next_profile


def _error(status_code: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status_code, detail={"error": {"code": code, "message": message}})


def _text(value: str | None, *, field: str, required: bool = False, max_length: int = 120) -> str:
    text = str(value or "").strip()
    if required and not text:
        raise _error(422, "ESTATE_BUILDING_INVALID_FIELD", f"{field}不能为空")
    if len(text) > max_length:
        raise _error(422, "ESTATE_BUILDING_INVALID_FIELD", f"{field}长度不能超过{max_length}")
    return text


def _units(value: int | None, *, fallback: int = 0) -> int:
    if value is None:
        return max(0, int(fallback))
    return max(0, int(value))


def _default_code() -> str:
    return f"L43{uuid.uuid4().hex[:8].upper()}"


def _row_payload(payload: EstateBuildingCreate, *, created_by: str, item_id: str | None = None) -> dict[str, Any]:
    name = _text(payload.name, field="楼盘名称", required=True, max_length=120)
    design_units = _units(payload.designUnits)
    return {
        "id": item_id or str(uuid.uuid4()),
        "code": _text(payload.code, field="楼盘编码", max_length=64) or _default_code(),
        "name": name,
        "alias": _text(payload.alias, field="楼盘别名", max_length=120),
        "source": _text(payload.source, field="数据来源", max_length=32) or "ERP",
        "province": _text(payload.province, field="省", max_length=32) or "湖南省",
        "city": _text(payload.city, field="市", max_length=32) or "长沙市",
        "district": _text(payload.district, field="区/县", max_length=32),
        "address": _text(payload.address, field="详细地址", max_length=255),
        "attr": _text(payload.attr, field="楼盘属性", max_length=32) or "重点楼盘",
        "type": _text(payload.type, field="楼盘类型", max_length=32) or "毛坯",
        "company": _text(payload.company, field="所属门店", max_length=80),
        "creator": _text(payload.creator, field="创建人", max_length=80),
        "developer": _text(payload.developer, field="开发商", max_length=120) or "长沙润湘置业开发有限公司",
        "property_company": _text(payload.propertyCompany, field="物业", max_length=120) or "暂无资料",
        "price_per_sqm": _text(payload.pricePerSqm, field="当前售价", max_length=32) or "8500",
        "design_units": design_units,
        "building_units": _units(payload.buildingUnits, fallback=design_units),
        "completed_units": _units(payload.completedUnits, fallback=design_units),
        "enabled": bool(payload.enabled),
        "created_by": created_by,
    }


async def ensure_default_estate_buildings(db: AsyncSession) -> None:
    repo = EstateBuildingRepository(db)
    if await repo.has_any():
        return
    for seed in DEFAULT_ESTATE_BUILDINGS:
        await repo.create(
            {
                "id": str(uuid.uuid4()),
                "code": seed["code"],
                "name": seed["name"],
                "alias": seed.get("alias") or "",
                "source": seed.get("source") or "ERP",
                "province": seed.get("province") or "湖南省",
                "city": seed.get("city") or "长沙市",
                "district": seed.get("district") or "",
                "address": seed.get("address") or "",
                "attr": seed.get("attr") or "重点楼盘",
                "type": seed.get("type") or "毛坯",
                "company": seed.get("company") or "",
                "creator": seed.get("creator") or "",
                "developer": seed.get("developer") or "长沙润湘置业开发有限公司",
                "property_company": seed.get("property_company") or "暂无资料",
                "price_per_sqm": seed.get("price_per_sqm") or "8500",
                "design_units": int(seed.get("design_units") or 0),
                "building_units": int(seed.get("building_units") or 0),
                "completed_units": int(seed.get("completed_units") or 0),
                "enabled": True,
                "created_by": "system",
            }
        )


def _estate_building_api_dict(item) -> dict[str, Any]:
    data = item.to_dict()
    data["linkageLabel"] = linkage_label(
        code=data.get("code", ""),
        source=data.get("source", ""),
        detail_profile=data.get("detailProfile"),
    )
    return normalize_estate_building_api_dict(data)


async def list_estate_buildings(
    db: AsyncSession,
    keyword: str | None = None,
    *,
    district: str | None = None,
    city: str | None = None,
    attr: str | None = None,
    building_type: str | None = None,
    link_tab: str | None = None,
    branch_region: str | None = None,
    page: int | None = None,
    page_size: int | None = None,
    allowed_building_ids: frozenset[str] | None = None,
) -> dict[str, Any]:
    await ensure_default_estate_buildings(db)
    repo = EstateBuildingRepository(db)
    kw = keyword.strip() if keyword else None
    dist = district.strip() if district else None
    city_val = city.strip() if city else None
    attr_val = attr.strip() if attr else None
    type_val = building_type.strip() if building_type else None
    tab = normalize_link_tab(link_tab)
    hidden_erp_codes = await load_erp_codes_claimed_by_fang_links(db)
    count_kw = dict(
        keyword=kw,
        district=dist,
        city=city_val,
        attr=attr_val,
        building_type=type_val,
        link_tab=tab,
        hidden_erp_codes=hidden_erp_codes,
    )

    current_page = max(1, int(page or 1))
    size = min(MAX_ESTATE_LIST_PAGE_SIZE, max(1, int(page_size or DEFAULT_ESTATE_LIST_PAGE_SIZE)))
    scope_ids = allowed_building_ids
    total = await repo.count_items(**count_kw, allowed_building_ids=scope_ids)
    region = (branch_region or "").strip() or None
    items = await repo.list_items(
        **count_kw,
        allowed_building_ids=scope_ids,
        branch_region=region,
        offset=(current_page - 1) * size,
        limit=size,
    )
    buildings = [_estate_building_api_dict(item) for item in items]
    await apply_linked_erp_fields_to_api_buildings(db, buildings)
    await apply_erp_unit_counts_to_api_buildings(db, buildings)
    await apply_estate_manager_contacts_to_api_buildings(db, buildings)
    apply_estate_households_display_to_api_buildings(buildings)
    return {
        "buildings": buildings,
        "total": total,
        "page": current_page,
        "page_size": size,
        "has_more": current_page * size < total,
    }


async def get_estate_building(db: AsyncSession, item_id: str) -> dict[str, Any]:
    await ensure_default_estate_buildings(db)
    item = await EstateBuildingRepository(db).get(item_id)
    if item is None:
        raise _error(404, "ESTATE_BUILDING_NOT_FOUND", "楼盘不存在")
    building = _estate_building_api_dict(item)
    await apply_linked_erp_fields_to_api_buildings(db, [building])
    await apply_erp_unit_counts_to_api_buildings(db, [building])
    await apply_estate_manager_contacts_to_api_buildings(db, [building])
    apply_estate_households_display_to_api_buildings([building])
    return {"building": building}


async def create_estate_building(db: AsyncSession, user: User, payload: EstateBuildingCreate) -> dict[str, Any]:
    await ensure_default_estate_buildings(db)
    repo = EstateBuildingRepository(db)
    data = _row_payload(payload, created_by=str(user.uid))
    if await repo.get_by_name(data["name"]):
        raise _error(409, "ESTATE_BUILDING_NAME_EXISTS", "该楼盘名称已存在")
    if await repo.get_by_code(data["code"]):
        raise _error(409, "ESTATE_BUILDING_CODE_EXISTS", "该楼盘编码已存在")
    try:
        item = await repo.create(data)
    except IntegrityError as exc:
        raise _error(409, "ESTATE_BUILDING_EXISTS", "楼盘已存在") from exc
    building = _estate_building_api_dict(item)
    await apply_linked_erp_fields_to_api_buildings(db, [building])
    await apply_erp_unit_counts_to_api_buildings(db, [building])
    await apply_estate_manager_contacts_to_api_buildings(db, [building])
    apply_estate_households_display_to_api_buildings([building])
    return {"building": building}


_PLAN_FILE_TYPES = {
    ".doc": "application/msword",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xls": "application/vnd.ms-excel",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".pdf": "application/pdf",
    ".dwg": "application/acad",
    ".dxf": "application/dxf",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".gif": "image/gif",
}


def plan_upload_target(filename: str) -> tuple[str, str, str]:
    """前期产品：Word、Excel、PDF、CAD、常见图片，对象名不带原始路径。"""
    name = Path(str(filename or "")).name.strip()
    suffix = Path(name).suffix.lower()
    if not name or suffix not in _PLAN_FILE_TYPES:
        raise ValueError("仅支持 Word、Excel、PDF、CAD（dwg/dxf）及 JPG/PNG/WebP/GIF 图片")
    return name, f"estate-plans/{uuid.uuid4().hex}{suffix}", _PLAN_FILE_TYPES[suffix]


async def patch_estate_building(
    db: AsyncSession, item_id: str, payload: EstateBuildingPatch
) -> dict[str, Any]:
    repo = EstateBuildingRepository(db)
    item = await repo.get(item_id)
    if item is None:
        raise _error(404, "ESTATE_BUILDING_NOT_FOUND", "楼盘不存在")
    data: dict[str, Any] = {}
    if payload.attr is not None:
        attr = _text(payload.attr, field="楼盘属性", max_length=32)
        if attr not in _PATCHABLE_ATTRS:
            raise _error(422, "ESTATE_BUILDING_INVALID_ATTR", "楼盘属性无效")
        data["attr"] = attr
    if payload.enabled is not None:
        data["enabled"] = bool(payload.enabled)
    if not data:
        raise _error(422, "ESTATE_BUILDING_PATCH_EMPTY", "没有可更新的字段")
    await repo.update(item, data)
    await db.commit()
    building = _estate_building_api_dict(item)
    await apply_linked_erp_fields_to_api_buildings(db, [building])
    await apply_erp_unit_counts_to_api_buildings(db, [building])
    await apply_estate_manager_contacts_to_api_buildings(db, [building])
    apply_estate_households_display_to_api_buildings([building])
    return {"building": building}


_FLOOR_PLAN_IMAGE_TYPES = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".gif": "image/gif",
}


def floor_plan_image_upload_target(building_id: str, filename: str) -> tuple[str, str, str]:
    bid = str(building_id or "").strip()
    if not bid:
        raise ValueError("楼盘不存在")
    name = Path(str(filename or "")).name.strip()
    suffix = Path(name).suffix.lower()
    if not name or suffix not in _FLOOR_PLAN_IMAGE_TYPES:
        raise ValueError("仅支持 JPG/PNG/WebP/GIF 户型图")
    object_name = f"estate-huxing/{bid}/{uuid.uuid4().hex}{suffix if suffix != '.jpeg' else '.jpg'}"
    return name, object_name, _FLOOR_PLAN_IMAGE_TYPES[suffix]


def _floor_plan_area_number(area_text: str) -> str:
    raw = str(area_text or "").strip().replace("（建面）", "").replace("(建面)", "").replace("㎡", "")
    match = re.search(r"[\d.]+", raw)
    if not match:
        raise ValueError("请填写有效面积")
    return match.group(0)


def _resolve_floor_plan_label(raw: dict[str, Any]) -> str:
    label = str(raw.get("label") or "").strip()
    if label in FLOOR_PLAN_ROOM_LABELS:
        return label
    rooms_val = raw.get("rooms")
    try:
        rooms_n = int(rooms_val) if rooms_val is not None else 0
    except (TypeError, ValueError):
        rooms_n = 0
    if rooms_n in _ROOM_LABEL:
        return _ROOM_LABEL[rooms_n]
    for text in (raw.get("layout"), raw.get("title"), label):
        s = str(text or "").strip()
        if not s:
            continue
        _, inferred = floor_plan_rooms(s)
        if inferred in FLOOR_PLAN_ROOM_LABELS:
            return inferred
    raise ValueError("请选择几居")


def coerce_floor_plan_item(raw: dict[str, Any]) -> dict[str, Any]:
    plan_id = str(raw.get("id") or "").strip() or f"fp-{uuid.uuid4().hex[:10]}"
    label = _resolve_floor_plan_label(raw)
    area_num = _floor_plan_area_number(str(raw.get("area") or ""))
    image = str(raw.get("image") or raw.get("imageUrl") or "").strip()
    if not image:
        raise ValueError("请上传户型图")
    title = f"{area_num}平户型"
    rooms = _LABEL_TO_ROOMS[label]
    shaped = floor_plan_unit(
        index=1,
        title=title,
        image=image,
        layout=title,
        area=area_num,
    )
    shaped["id"] = plan_id
    shaped["rooms"] = rooms
    shaped["label"] = label
    return shaped


class EstateFloorPlanInput(BaseModel):
    id: str = Field(default="", max_length=64)
    label: str = Field(min_length=1, max_length=8)
    area: str = Field(min_length=1, max_length=40)
    image: str = Field(min_length=1, max_length=500)


class EstateFloorPlansPut(BaseModel):
    floor_plans: list[EstateFloorPlanInput] = Field(default_factory=list, alias="floorPlans")

    model_config = {"populate_by_name": True}


async def patch_estate_building_manager(
    db: AsyncSession, item_id: str, payload: EstateBuildingManagerPatch
) -> dict[str, Any]:
    repo = EstateBuildingRepository(db)
    item = await repo.get(item_id)
    if item is None:
        raise _error(404, "ESTATE_BUILDING_NOT_FOUND", "楼盘不存在")
    profile = apply_estate_manager_to_profile(item.detail_profile, payload.estate_manager)
    await repo.update(item, {"detail_profile": profile})
    await db.commit()
    building = _estate_building_api_dict(item)
    await apply_linked_erp_fields_to_api_buildings(db, [building])
    await apply_erp_unit_counts_to_api_buildings(db, [building])
    await apply_estate_manager_contacts_to_api_buildings(db, [building])
    apply_estate_households_display_to_api_buildings([building])
    return {"building": building}


async def _estate_building_after_floor_plan_change(db: AsyncSession, item: Any) -> dict[str, Any]:
    building = _estate_building_api_dict(item)
    await apply_linked_erp_fields_to_api_buildings(db, [building])
    await apply_erp_unit_counts_to_api_buildings(db, [building])
    await apply_estate_manager_contacts_to_api_buildings(db, [building])
    apply_estate_households_display_to_api_buildings([building])
    return {"building": building}


async def replace_estate_building_floor_plans(
    db: AsyncSession, item_id: str, payload: EstateFloorPlansPut
) -> dict[str, Any]:
    repo = EstateBuildingRepository(db)
    item = await repo.get(item_id)
    if item is None:
        raise _error(404, "ESTATE_BUILDING_NOT_FOUND", "楼盘不存在")
    try:
        plans = [coerce_floor_plan_item(row.model_dump()) for row in payload.floor_plans]
    except ValueError as exc:
        raise _error(422, "ESTATE_FLOOR_PLAN_INVALID", str(exc)) from exc
    await repo.update(item, {"floor_plans": plans})
    await db.commit()
    return await _estate_building_after_floor_plan_change(db, item)


async def append_estate_building_floor_plan(
    db: AsyncSession, item_id: str, payload: EstateFloorPlanInput
) -> dict[str, Any]:
    repo = EstateBuildingRepository(db)
    item = await repo.get(item_id)
    if item is None:
        raise _error(404, "ESTATE_BUILDING_NOT_FOUND", "楼盘不存在")
    try:
        row = coerce_floor_plan_item(payload.model_dump())
    except ValueError as exc:
        raise _error(422, "ESTATE_FLOOR_PLAN_INVALID", str(exc)) from exc
    plans = list(item.floor_plans or [])
    key = str(row["id"])
    if any(str(p.get("id") or "") == key for p in plans):
        raise _error(422, "ESTATE_FLOOR_PLAN_INVALID", "户型已存在")
    plans.append(row)
    await repo.update(item, {"floor_plans": plans})
    await db.commit()
    return await _estate_building_after_floor_plan_change(db, item)


def _floor_plan_row_index(plans: list[dict[str, Any]], plan_id: str) -> int:
    pid = str(plan_id or "").strip()
    if not pid:
        return -1
    for i, row in enumerate(plans):
        rid = str(row.get("id") or "").strip()
        if rid and rid == pid:
            return i
    if pid.isdigit():
        alt = f"fp-{pid}"
        for i, row in enumerate(plans):
            if str(row.get("id") or "").strip() == alt:
                return i
        n = int(pid)
        if 1 <= n <= len(plans):
            row = plans[n - 1]
            rid = str(row.get("id") or "").strip()
            if rid in {pid, alt}:
                return n - 1
    return -1


async def patch_estate_building_floor_plan(
    db: AsyncSession, item_id: str, plan_id: str, payload: EstateFloorPlanInput
) -> dict[str, Any]:
    repo = EstateBuildingRepository(db)
    item = await repo.get(item_id)
    if item is None:
        raise _error(404, "ESTATE_BUILDING_NOT_FOUND", "楼盘不存在")
    pid = str(plan_id or "").strip()
    plans = list(item.floor_plans or [])
    idx = _floor_plan_row_index(plans, pid)
    if idx < 0:
        raise _error(404, "ESTATE_FLOOR_PLAN_NOT_FOUND", "户型不存在")
    pid = str(plans[idx].get("id") or pid).strip() or pid
    raw = payload.model_dump()
    if not str(raw.get("id") or "").strip():
        raw["id"] = pid
    try:
        row = coerce_floor_plan_item(raw)
    except ValueError as exc:
        raise _error(422, "ESTATE_FLOOR_PLAN_INVALID", str(exc)) from exc
    plans[idx] = row
    await repo.update(item, {"floor_plans": plans})
    await db.commit()
    return await _estate_building_after_floor_plan_change(db, item)


async def delete_estate_building_floor_plan(
    db: AsyncSession, item_id: str, plan_id: str
) -> dict[str, Any]:
    repo = EstateBuildingRepository(db)
    item = await repo.get(item_id)
    if item is None:
        raise _error(404, "ESTATE_BUILDING_NOT_FOUND", "楼盘不存在")
    plans = list(item.floor_plans or [])
    idx = _floor_plan_row_index(plans, plan_id)
    if idx < 0:
        raise _error(404, "ESTATE_FLOOR_PLAN_NOT_FOUND", "户型不存在")
    next_plans = [p for i, p in enumerate(plans) if i != idx]
    await repo.update(item, {"floor_plans": next_plans})
    await db.commit()
    return await _estate_building_after_floor_plan_change(db, item)


async def delete_estate_building(db: AsyncSession, item_id: str) -> dict[str, Any]:
    repo = EstateBuildingRepository(db)
    item = await repo.get(item_id)
    if item is None:
        raise _error(404, "ESTATE_BUILDING_NOT_FOUND", "楼盘不存在")
    await repo.delete(item)
    return {"ok": True}
