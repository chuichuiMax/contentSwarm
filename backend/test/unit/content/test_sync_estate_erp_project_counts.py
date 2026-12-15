from __future__ import annotations

import importlib.util
from pathlib import Path

_MODULE = Path(__file__).resolve().parents[3] / "scripts" / "sync_estate_erp_project_counts.py"
_spec = importlib.util.spec_from_file_location("sync_estate_erp_project_counts", _MODULE)
assert _spec and _spec.loader
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)
resolve_erp_codes = _mod.resolve_erp_codes


def test_resolve_erp_codes_fang_via_map():
    fang_map = {"F2710087661": {"L00007836", "L00004054"}}
    assert resolve_erp_codes("F2710087661", fang_map) == {"L00007836", "L00004054"}


def test_resolve_erp_codes_erp_native():
    assert resolve_erp_codes("L43011120712", {}) == {"L43011120712"}


def test_resolve_erp_codes_numeric_fang_id():
    fang_map = {"F2710087661": {"L00007836"}}
    assert resolve_erp_codes("2710087661", fang_map) == {"L00007836"}