from __future__ import annotations

from yuxi.services.estate_erp_units import erp_estate_codes
from yuxi.services.hi_run_designer_service import normalize_designer_store, looks_like_employee_code


def test_erp_estate_codes_merges_profile_and_building_code():
    codes = erp_estate_codes(
        "F2710697498",
        {"erpEstateCodes": ["L00003371", "L43010519651"]},
    )
    assert codes == ["L00003371", "L43010519651"]


def test_erp_estate_codes_includes_native_l_code():
    codes = erp_estate_codes("L43011120712", {})
    assert codes == ["L43011120712"]


def test_erp_estate_codes_from_estate_informations_only():
    codes = erp_estate_codes("F2710697498", {"estateInformations": [{"code": "L00004985"}]})
    assert codes == ["L00004985"]


def test_erp_estate_codes_empty_when_fang_unlinked():
    assert erp_estate_codes("F2715048404", {}) == []


def test_normalize_designer_store_prefixes_changsha():
    assert normalize_designer_store("芙蓉店") == "长沙芙蓉店"
    assert normalize_designer_store("长沙河西店") == "长沙河西店"


def test_looks_like_employee_code():
    assert looks_like_employee_code("H03033")
    assert not looks_like_employee_code("李申彪")
