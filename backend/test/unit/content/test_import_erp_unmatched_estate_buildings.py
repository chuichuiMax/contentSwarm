from __future__ import annotations

import importlib.util
from pathlib import Path

_MODULE = Path(__file__).resolve().parents[3] / "scripts" / "import_erp_unmatched_estate_buildings.py"
_spec = importlib.util.spec_from_file_location("import_erp_unmatched_estate_buildings", _MODULE)
assert _spec and _spec.loader
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)
load_erp_unmatched_codes = _mod.load_erp_unmatched_codes


def test_load_erp_unmatched_codes_from_desktop_xlsx():
    xlsx = Path(r"C:/Users/10533/Desktop/楼盘/楼盘管理-名称别名地址模糊关联-v3.xlsx")
    if not xlsx.is_file():
        return
    codes = load_erp_unmatched_codes(xlsx)
    assert len(codes) > 1000
    assert codes[0] == "L00000003"
    assert len(codes) == len(set(codes))