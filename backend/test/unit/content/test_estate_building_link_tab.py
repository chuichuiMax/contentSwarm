from __future__ import annotations

import pytest

from sqlalchemy import select

from yuxi.services.estate_building_link_tab import (
    LINK_TAB_ERP_UNMATCHED,
    LINK_TAB_FANG_UNMATCHED,
    LINK_TAB_LINKED,
    apply_hide_rows_claimed_by_fang_link,
    linkage_label,
    normalize_link_tab,
)
from yuxi.storage.postgres.models_content import EstateBuilding


def test_normalize_link_tab_accepts_known_values():
    assert normalize_link_tab("linked") == LINK_TAB_LINKED
    assert normalize_link_tab(" fang_unmatched ") == LINK_TAB_FANG_UNMATCHED
    assert normalize_link_tab(None) is None
    assert normalize_link_tab("") is None


def test_normalize_link_tab_rejects_unknown():
    with pytest.raises(ValueError, match="link_tab"):
        normalize_link_tab("bad")


@pytest.mark.parametrize(
    ("code", "source", "profile", "expected"),
    [
        ("L001", "ERP未匹配", {}, "ERP未匹配"),
        ("F123", "房天下", {"erpEstateCodes": ["E1"]}, "已关联"),
        ("F123", "房天下", {"estateInformations": [{"code": "x"}]}, "已关联"),
        ("F123", "房天下", {}, "房天下未匹配"),
        ("L001", "ERP", {}, "ERP"),
    ],
)
def test_linkage_label(code, source, profile, expected):
    assert linkage_label(code=code, source=source, detail_profile=profile) == expected


def test_hide_rows_claimed_by_fang_link_filters_non_f_claimed():
    query = apply_hide_rows_claimed_by_fang_link(
        select(EstateBuilding), frozenset({"L00008555"})
    )
    compiled = str(query.compile(compile_kwargs={"literal_binds": True}))
    assert "L00008555" in compiled.upper() or "l00008555" in compiled.lower()


def test_hide_rows_claimed_by_fang_link_noop_when_empty():
    base = select(EstateBuilding)
    assert apply_hide_rows_claimed_by_fang_link(base, frozenset()) is base