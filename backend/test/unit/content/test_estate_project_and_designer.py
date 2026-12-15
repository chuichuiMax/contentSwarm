from __future__ import annotations

from yuxi.services.estate_project_service import erp_estate_codes
from yuxi.services.hi_run_designer_service import (
    looks_like_employee_code,
    normalize_designer_cases,
    normalize_designer_store,
)


def test_erp_estate_codes_merges_profile_and_building_code():
    codes = erp_estate_codes(
        "F2710697498",
        {"erpEstateCodes": ["L00003371", "L43010519651"]},
    )
    assert codes == ["L00003371", "L43010519651"]


def test_erp_estate_codes_includes_native_l_code():
    codes = erp_estate_codes("L43011120712", {})
    assert codes == ["L43011120712"]


def test_normalize_designer_store_prefixes_changsha():
    assert normalize_designer_store("芙蓉店") == "长沙芙蓉店"
    assert normalize_designer_store("长沙河西店") == "长沙河西店"


def test_looks_like_employee_code():
    assert looks_like_employee_code("H03033")
    assert not looks_like_employee_code("李申彪")


def test_normalize_designer_cases_maps_hi_run_fields():
    cases = normalize_designer_cases(
        [
            {
                "id": 1677,
                "title": "星美.新外滩",
                "thumb": "",
                "url": "https://www.hi-run.com/chengshimuwu/1677.html",
                "loupan": "星美.新外滩",
                "fengge": "复合写意",
                "huxing": "大平层",
                "ztmianji": "335",
                "pics": [{"url": "https://file.hi-run.com/a.jpg", "alt": "image12"}],
            }
        ]
    )
    assert cases[0]["thumb"] == "https://file.hi-run.com/a.jpg"
    assert cases[0]["huxing"] == "大平层"
    assert cases[0]["ztmianji"] == "335"
