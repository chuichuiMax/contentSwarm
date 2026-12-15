"""Fuzzy match Fang housedetail rows to ERP estate_informations (same city)."""

from __future__ import annotations

import re
from collections import defaultdict
from typing import Any

from yuxi.services.fang_loupan_list_rules import should_exclude_pure_commercial_tags

_ALIAS_SPLIT = re.compile(r"[,，;；/|、]")


def _norm_token(text: str) -> str:
    return re.sub(r"[\s·.。\-—_''""]+", "", (text or "").strip()).casefold()


def _names(name: str, alias: str) -> list[str]:
    out: list[str] = []
    for raw in (name, alias):
        for part in [raw, *_ALIAS_SPLIT.split(raw or "")]:
            token = _norm_token(part)
            if token and token not in out:
                out.append(token)
    return out


def names_cross_match(
    fang_name: str,
    fang_alias: str,
    erp_name: str,
    erp_alias: str,
) -> bool:
    fn = _names(fang_name, fang_alias)
    en = _names(erp_name, erp_alias or "")
    for a in fn:
        for b in en:
            if not a or not b:
                continue
            if a == b or (len(a) >= 2 and a in b) or (len(b) >= 2 and b in a):
                return True
    return False


def _norm_addr(text: str) -> str:
    text = re.sub(r"^\[[^]]+\]\s*", "", text or "")
    return _norm_token(text)


def address_fuzzy_match(fang_addr: str, erp_addr: str, *, min_overlap: int = 4) -> bool:
    a, b = _norm_addr(fang_addr), _norm_addr(erp_addr)
    if not a or not b:
        return False
    if a in b or b in a:
        return True
    shorter, longer = (a, b) if len(a) <= len(b) else (b, a)
    if len(shorter) >= min_overlap and shorter in longer:
        return True
    return False


def city_key(city: str) -> str:
    text = (city or "").strip().replace("湘西土家族苗族自治州", "湘西")
    if text.endswith("市"):
        return text[:-1]
    return text


def fang_row_tags(row: dict[str, Any]) -> str:
    return str(row.get("tags") or row.get("物业类别") or "")


def match_fang_to_erp(
    fang_rows: list[dict[str, Any]],
    erp_rows: list[dict[str, Any]],
    *,
    skip_fang_codes: set[str] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """Return (linked_rows, fang_unmatched, erp_unmatched_codes sketch)."""
    skip_fang_codes = skip_fang_codes or set()
    erp_by_city: dict[str, list[dict]] = defaultdict(list)
    for row in erp_rows:
        erp_by_city[city_key(str(row.get("city_name") or ""))].append(row)

    linked: list[dict[str, Any]] = []
    unmatched_fang: list[dict[str, Any]] = []
    matched_erp_codes: set[str] = set()

    for fang in fang_rows:
        code = str(fang.get("code") or fang.get("房天下编码") or "")
        if code in skip_fang_codes:
            continue
        tags = fang_row_tags(fang)
        if should_exclude_pure_commercial_tags(tags):
            continue
        city = city_key(str(fang.get("city") or fang.get("房天下城市") or ""))
        candidates = erp_by_city.get(city, [])
        hits: list[dict] = []
        fname = str(fang.get("name") or fang.get("房天下名称") or fang.get("楼盘名称") or "")
        falias = str(fang.get("alias") or fang.get("房天下别名") or fang.get("别名") or "")
        faddr = str(fang.get("address") or fang.get("房天下地址") or fang.get("楼盘地址") or "")
        for erp in candidates:
            erp_code = str(erp.get("code") or "").strip()
            if names_cross_match(
                fname,
                falias,
                str(erp.get("name") or ""),
                str(erp.get("alias") or ""),
            ) or address_fuzzy_match(faddr, str(erp.get("address") or "")):
                hits.append(erp)
                matched_erp_codes.add(erp_code)
        if hits:
            linked.append(
                {
                    "匹配方式": "名称别名/地址",
                    "房天下名称": fname,
                    "房天下别名": falias,
                    "房天下编码": code,
                    "房天下城市": city,
                    "房天下地址": faddr,
                    "房天下物业类别": tags,
                    "ERP命中数": len(hits),
                    "ERP编码": "；".join(sorted({str(h.get("code") or "") for h in hits})),
                    "ERP名称": "；".join(str(h.get("name") or "") for h in hits[:5]),
                }
            )
        else:
            unmatched_fang.append(fang)

    unmatched_erp = [r for r in erp_rows if str(r.get("code") or "") not in matched_erp_codes]
    return linked, unmatched_fang, unmatched_erp


def write_match_excel(
    path,
    *,
    linked: list[dict[str, Any]],
    fang_unmatched: list[dict[str, Any]],
    erp_unmatched: list[dict[str, Any]],
) -> None:
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "已关联"
    if linked:
        headers = list(linked[0].keys())
        ws.append(headers)
        for row in linked:
            ws.append([row.get(h, "") for h in headers])
    ws2 = wb.create_sheet("房天下未匹配")
    if fang_unmatched:
        headers = [
            "房天下名称",
            "房天下别名",
            "房天下编码",
            "房天下城市",
            "房天下地址",
            "房天下物业类别",
        ]
        ws2.append(headers)
        for row in fang_unmatched:
            ws2.append(
                [
                    row.get("name") or row.get("楼盘名称") or row.get("房天下名称"),
                    row.get("alias") or row.get("别名"),
                    row.get("code") or row.get("房天下编码"),
                    row.get("city") or row.get("房天下城市"),
                    row.get("address") or row.get("楼盘地址"),
                    fang_row_tags(row),
                ]
            )
    ws3 = wb.create_sheet("ERP未匹配")
    if erp_unmatched:
        headers = ["ERP名称", "ERP别名", "ERP编码", "ERP城市", "ERP区县", "ERP地址"]
        ws3.append(headers)
        for row in erp_unmatched:
            ws3.append(
                [
                    row.get("name"),
                    row.get("alias"),
                    row.get("code"),
                    row.get("city_name"),
                    row.get("district_name"),
                    row.get("address"),
                ]
            )
    wb.save(path)