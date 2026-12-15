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


def loupan_row_skips_detail_pipeline(row: dict) -> bool:
    """与 mark-deleted 一致：已删或应删的楼盘不再抓详情/不写进度。"""
    if row.get("deleted"):
        return True
    return should_mark_deleted(price=row.get("price"), name=row.get("name"))


def loupan_skip_ids(rows: list[dict]) -> set[str]:
    return {str(row["id"]) for row in rows if row.get("id") and loupan_row_skips_detail_pipeline(row)}


def prune_housedetail_done(done: set[str], skip_ids: set[str]) -> tuple[set[str], int]:
    removed = done & skip_ids
    return done - skip_ids, len(removed)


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