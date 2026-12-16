"""Rules for hunan-loupan.json: deletion flags and Fang tag filtering."""

from __future__ import annotations

import re

_LAND_PARCEL = re.compile(r"^\[\d{4}\].*号$")
_QUOTED_ADDRESS = re.compile(r"^「.+」$")
_ADMIN_PLACE = re.compile(r"(村|社区|街道办事处|街道办)")


def price_is_pending(price: str | None) -> bool:
    text = (price or "").strip()
    return not text or "待定" in text


def lacks_concrete_loupan_name(name: str) -> bool:
    text = (name or "").strip()
    if not text:
        return True
    if _LAND_PARCEL.search(text):
        return True
    if _QUOTED_ADDRESS.search(text):
        return True
    if _ADMIN_PLACE.search(text):
        return True
    if re.search(r"编码[：:]", text):
        return True
    return False


def should_mark_deleted(*, price: str | None, name: str | None) -> bool:
    """价格待定且无具体楼盘名（地块编号/引号地址/村镇街道等）。"""
    return price_is_pending(price) and lacks_concrete_loupan_name(name)


_RESIDENTIAL_HINTS = (
    "住宅",
    "洋房",
    "别墅",
    "合院",
    "低密",
    "改善",
    "商住",
    "文旅",
    "现房",
    "豪庭",
    "府",
    "苑",
    "城",
    "园",
    "居",
)


def should_exclude_pure_commercial_tags(tags: str | None) -> bool:
    """仅剔除纯公寓/纯写字楼/纯商铺；与住宅并存的不剔除。"""
    text = (tags or "").strip()
    if not text:
        return False
    if any(h in text for h in _RESIDENTIAL_HINTS):
        return False
    tokens = [t for t in re.split(r"\s+", text) if t and t not in {"在售", "待售", "售完"}]
    if not tokens:
        return False
    commercial = all(t in {"公寓", "写字楼", "商铺", "LOFT", "酒店式公寓"} for t in tokens)
    if commercial:
        return True
    if "写字楼" in text and "住宅" not in text:
        return True
    if "商铺" in text and "住宅" not in text and "底商" not in text:
        return True
    if "公寓" in text and "住宅" not in text and "商住" not in text:
        return True
    return False