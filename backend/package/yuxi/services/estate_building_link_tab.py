"""楼盘列表：已关联 / 房天下未匹配 / ERP未匹配 筛选。"""

from __future__ import annotations

import json

from sqlalchemy import func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from yuxi.services.estate_erp_units import erp_estate_codes
from yuxi.storage.postgres.models_content import EstateBuilding

LINK_TAB_LINKED = "linked"
LINK_TAB_FANG_UNMATCHED = "fang_unmatched"
LINK_TAB_ERP_UNMATCHED = "erp_unmatched"

LINK_TAB_LABELS: dict[str, str] = {
    LINK_TAB_LINKED: "已关联",
    LINK_TAB_FANG_UNMATCHED: "房天下未匹配",
    LINK_TAB_ERP_UNMATCHED: "ERP未匹配",
}

VALID_LINK_TABS = frozenset(LINK_TAB_LABELS)

_ERP_LINKED_SQL = text(
    """
    (
      coalesce(jsonb_array_length((detail_profile::jsonb)->'erpEstateCodes'), 0) > 0
      OR coalesce(jsonb_array_length((detail_profile::jsonb)->'estateInformations'), 0) > 0
    )
    """
)

_ERP_NOT_LINKED_SQL = text(
    """
    coalesce(jsonb_array_length((detail_profile::jsonb)->'erpEstateCodes'), 0) = 0
    AND coalesce(jsonb_array_length((detail_profile::jsonb)->'estateInformations'), 0) = 0
    """
)

def normalize_link_tab(value: str | None) -> str | None:
    tab = (value or "").strip()
    if not tab:
        return None
    if tab not in VALID_LINK_TABS:
        msg = f"link_tab must be one of {sorted(VALID_LINK_TABS)}"
        raise ValueError(msg)
    return tab


async def load_erp_codes_claimed_by_fang_links(db: AsyncSession) -> frozenset[str]:
    """房天下 F 行引用的 ERP 编码（一次扫 F 行，避免列表 COUNT  correlated 子查询卡死）。"""
    result = await db.execute(
        select(EstateBuilding.code, EstateBuilding.detail_profile).where(
            EstateBuilding.code.ilike("F%")
        )
    )
    claimed: set[str] = set()
    for code, profile in result.all():
        if isinstance(profile, str):
            try:
                profile = json.loads(profile or "{}")
            except json.JSONDecodeError:
                profile = {}
        if not isinstance(profile, dict):
            profile = {}
        for erp_code in erp_estate_codes(code or "", profile):
            claimed.add(erp_code)
    return frozenset(claimed)


def apply_hide_rows_claimed_by_fang_link(query, hidden_erp_codes: frozenset[str]):
    """列表中隐藏已被房天下行引用的非 F 编码行（库内仍保留供叠加）。"""
    if not hidden_erp_codes:
        return query
    code_upper = func.upper(func.trim(EstateBuilding.code))
    return query.where(
        or_(
            EstateBuilding.code.ilike("F%"),
            ~code_upper.in_(hidden_erp_codes),
        )
    )


def apply_link_tab_filter(query, link_tab: str | None):
    tab = normalize_link_tab(link_tab)
    if tab is None:
        return query
    if tab == LINK_TAB_ERP_UNMATCHED:
        return query.where(EstateBuilding.source == LINK_TAB_LABELS[LINK_TAB_ERP_UNMATCHED])
    query = query.where(EstateBuilding.code.ilike("F%"))
    if tab == LINK_TAB_LINKED:
        return query.where(_ERP_LINKED_SQL)
    return query.where(_ERP_NOT_LINKED_SQL)


def linkage_label(*, code: str, source: str, detail_profile: dict | None) -> str:
    profile = detail_profile if isinstance(detail_profile, dict) else {}
    if (source or "").strip() == LINK_TAB_LABELS[LINK_TAB_ERP_UNMATCHED]:
        return LINK_TAB_LABELS[LINK_TAB_ERP_UNMATCHED]
    if (code or "").strip().upper().startswith("F"):
        codes = profile.get("erpEstateCodes")
        infos = profile.get("estateInformations")
        if (isinstance(codes, list) and codes) or (isinstance(infos, list) and infos):
            return LINK_TAB_LABELS[LINK_TAB_LINKED]
        return LINK_TAB_LABELS[LINK_TAB_FANG_UNMATCHED]
    if (source or "").strip():
        return source.strip()
    return "—"