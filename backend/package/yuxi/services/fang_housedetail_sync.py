"""Map Fang.com housedetail JSON rows onto estate_buildings fields."""

from __future__ import annotations

import re
from typing import Any

DISTRICT_SHORT: dict[str, str] = {
    "开福": "开福区",
    "天心": "天心区",
    "雨花": "雨花区",
    "岳麓": "岳麓区",
    "芙蓉": "芙蓉区",
    "望城": "望城区",
    "长沙县": "长沙县",
    "浏阳": "浏阳市",
    "宁乡": "宁乡市",
}

_NO_DATA = {"", "暂无资料", "暂无", "—", "-"}


def city_name(value: str) -> str:
    text = (value or "").strip() or "长沙"
    if text.endswith("市") or text.endswith("州"):
        return text[:32]
    return f"{text}市"[:32]


def _text(value: str, *, max_len: int) -> str:
    return (value or "").strip()[:max_len]


def parse_district_address(address: str) -> tuple[str, str]:
    text = (address or "").strip()
    if not text:
        return "", ""
    for short in sorted(DISTRICT_SHORT, key=len, reverse=True):
        if text.startswith(short):
            rest = text[len(short) :].strip()
            return DISTRICT_SHORT[short], rest[:255]
    if text.endswith(("区", "县", "市")):
        for size in (3, 4, 2):
            head = text[:size]
            if head.endswith(("区", "县", "市")):
                return head[:32], text[size:].strip()[:255]
    return "", text[:255]


def price_per_sqm(row: dict[str, Any]) -> str:
    for key in ("楼盘概况单价", "参考价格"):
        text = (row.get(key) or "").strip()
        if not text:
            continue
        if "待定" in text:
            return "价格待定"
        match = re.search(r"(\d+)\s*元/㎡", text) or re.search(r"(\d+)\s*元/平方米", text)
        if match:
            return match.group(1)
        match = re.search(r"^(\d{3,6})$", text)
        if match:
            return match.group(1)
        if "万元" in text:
            return text[:32]
    return ""


def sale_attr(status: str) -> str:
    text = (status or "").strip()
    if text == "在售":
        return "现盘"
    if text == "待售":
        return "期盘"
    return ""


def building_type(decor: str) -> str:
    text = decor or ""
    if "精装" in text:
        return "精装"
    return ""


def parse_households(value: str) -> int:
    match = re.search(r"(\d+)", value or "")
    return int(match.group(1)) if match else 0


def has_housedetail_content(row: dict[str, Any]) -> bool:
    return bool(str(row.get("开发商") or "").strip() or str(row.get("楼盘地址") or "").strip())


def estate_update_from_housedetail(row: dict[str, Any]) -> dict[str, Any] | None:
    """Return estate_buildings column updates, or None when the row has no detail to sync."""
    if not has_housedetail_content(row):
        return None

    district, address = parse_district_address(str(row.get("楼盘地址") or ""))
    decor = str(row.get("装修状况") or "").strip()
    status = str(row.get("销售状态") or "").strip()
    price = price_per_sqm(row)
    households = parse_households(str(row.get("总户数") or ""))

    detail_profile = {
        "referencePrice": _text(str(row.get("参考价格") or ""), max_len=120),
        "unitPrice": _text(str(row.get("楼盘概况单价") or ""), max_len=120),
        "totalPrice": _text(str(row.get("楼盘概况总价") or ""), max_len=120),
        "saleStatus": _text(status, max_len=32),
        "decorStatus": _text(decor, max_len=32),
        "openingTime": _text(str(row.get("开盘时间") or ""), max_len=120),
        "deliveryTime": _text(str(row.get("交房时间") or ""), max_len=120),
        "landArea": _text(str(row.get("占地面积") or ""), max_len=64),
        "floorArea": _text(str(row.get("建筑面积") or ""), max_len=64),
        "plotRatio": _text(str(row.get("容积率") or ""), max_len=32),
        "households": _text(str(row.get("总户数") or ""), max_len=32),
        "buildingCount": _text(str(row.get("楼栋总数") or ""), max_len=32),
        "propertyFee": _text(str(row.get("物业费") or ""), max_len=120),
        "floorStatus": _text(str(row.get("楼层状况") or ""), max_len=120),
        "listUrl": _text(str(row.get("list_url") or ""), max_len=255),
        "sourceUrl": _text(str(row.get("source_url") or ""), max_len=255),
        "fangLoupanId": _text(str(row.get("id") or ""), max_len=32),
    }

    payload: dict[str, Any] = {
        "name": _text(str(row.get("楼盘名称") or ""), max_len=120),
        "alias": _text(str(row.get("别名") or ""), max_len=120),
        "developer": _text(str(row.get("开发商") or ""), max_len=120),
        "property_company": _text(str(row.get("物业公司") or ""), max_len=120) or "暂无资料",
        "address": address,
        "detail_profile": detail_profile,
    }
    if district:
        payload["district"] = district
    city = city_name(str(row.get("city") or ""))
    if city:
        payload["city"] = city
    attr = sale_attr(status)
    if attr:
        payload["attr"] = attr
    btype = building_type(decor)
    if btype:
        payload["type"] = btype
    elif decor and decor not in _NO_DATA:
        payload["type"] = "毛坯"
    if price:
        payload["price_per_sqm"] = price[:32]
    if households > 0:
        payload["design_units"] = households
        payload["building_units"] = households
    if not payload["name"]:
        return None
    return payload