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
from yuxi.services.estate_building_link_tab import linkage_label, normalize_link_tab
from yuxi.services.estate_erp_units import apply_erp_unit_counts_to_api_buildings
from yuxi.storage.postgres.models_business import User

DEFAULT_ESTATE_LIST_PAGE_SIZE = 20
MAX_ESTATE_LIST_PAGE_SIZE = 100

_CN_ROOM = {"一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6}
_ROOM_LABEL = {1: "一居", 2: "二居", 3: "三居", 4: "四居", 5: "五居", 6: "六居"}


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
    return data


async def list_estate_buildings(
    db: AsyncSession,
    keyword: str | None = None,
    *,
    district: str | None = None,
    city: str | None = None,
    attr: str | None = None,
    building_type: str | None = None,
    link_tab: str | None = None,
    page: int | None = None,
    page_size: int | None = None,
) -> dict[str, Any]:
    await ensure_default_estate_buildings(db)
    repo = EstateBuildingRepository(db)
    kw = keyword.strip() if keyword else None
    dist = district.strip() if district else None
    city_val = city.strip() if city else None
    attr_val = attr.strip() if attr else None
    type_val = building_type.strip() if building_type else None
    tab = normalize_link_tab(link_tab)
    count_kw = dict(
        keyword=kw,
        district=dist,
        city=city_val,
        attr=attr_val,
        building_type=type_val,
        link_tab=tab,
    )

    current_page = max(1, int(page or 1))
    size = min(MAX_ESTATE_LIST_PAGE_SIZE, max(1, int(page_size or DEFAULT_ESTATE_LIST_PAGE_SIZE)))
    total = await repo.count_items(**count_kw)
    items = await repo.list_items(**count_kw, offset=(current_page - 1) * size, limit=size)
    buildings = [_estate_building_api_dict(item) for item in items]
    await apply_erp_unit_counts_to_api_buildings(db, buildings)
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
    await apply_erp_unit_counts_to_api_buildings(db, [building])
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
    await apply_erp_unit_counts_to_api_buildings(db, [building])
    return {"building": building}


_PLAN_FILE_TYPES = {
    ".doc": "application/msword",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xls": "application/vnd.ms-excel",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".pdf": "application/pdf",
    ".dwg": "application/acad",
    ".dxf": "application/dxf",
}


def plan_upload_target(filename: str) -> tuple[str, str, str]:
    """整体产品方案收 Word、Excel、PDF、CAD（dwg/dxf），对象名不带原始路径。"""
    name = Path(str(filename or "")).name.strip()
    suffix = Path(name).suffix.lower()
    if not name or suffix not in _PLAN_FILE_TYPES:
        raise ValueError("仅支持 Word、Excel、PDF、CAD（dwg/dxf）")
    return name, f"estate-plans/{uuid.uuid4().hex}{suffix}", _PLAN_FILE_TYPES[suffix]


async def delete_estate_building(db: AsyncSession, item_id: str) -> dict[str, Any]:
    repo = EstateBuildingRepository(db)
    item = await repo.get(item_id)
    if item is None:
        raise _error(404, "ESTATE_BUILDING_NOT_FOUND", "楼盘不存在")
    await repo.delete(item)
    return {"ok": True}
