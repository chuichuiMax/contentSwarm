"""Import Excel「ERP未匹配」rows into estate_buildings from estate_informations.

For each ERP code in the sheet, load the canonical row in ``estate_informations``,
create or update ``estate_buildings`` (code = ERP code, source = ERP未匹配),
write ``detail_profile.erpEstateCodes`` / ``estateInformations``, and refresh
设计/在建/竣工户数 from ``project_informations`` (status=1).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import uuid
from collections import defaultdict
from pathlib import Path

try:
    import openpyxl
except ImportError:
    openpyxl = None  # type: ignore[assignment]

APP_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP_ROOT / "scripts"))
from sync_estate_erp_project_counts import _norm_code  # noqa: E402

SOURCE_LABEL = "ERP未匹配"
_PROFILE_TAG = "excel-erp-unmatched-v3"


def load_erp_unmatched_codes(path: Path) -> list[str]:
    if openpyxl is None:
        raise RuntimeError("openpyxl required")
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    if "ERP未匹配" not in wb.sheetnames:
        raise ValueError(f"missing sheet ERP未匹配 in {path}")
    ws = wb["ERP未匹配"]
    rows = ws.iter_rows(values_only=True)
    header = next(rows)
    col = {str(h).strip(): i for i, h in enumerate(header) if h}
    code_i = col.get("ERP编码")
    if code_i is None:
        raise ValueError(f"expected column ERP编码, got {list(col.keys())}")
    seen: set[str] = set()
    ordered: list[str] = []
    for row in rows:
        if not row:
            continue
        code = _norm_code(row[code_i] if code_i < len(row) else "")
        if not code or code in seen:
            continue
        seen.add(code)
        ordered.append(code)
    wb.close()
    return ordered


def _price_label(value: object) -> str:
    try:
        n = int(float(value or 0))
    except (TypeError, ValueError):
        return "8500"
    return str(n) if n > 0 else "8500"


def _text(value: object, *, default: str = "") -> str:
    text = str(value or "").strip()
    return text or default


def _profile_for_erp(erp: dict) -> dict:
    code = _norm_code(erp["code"])
    return {
        "erpEstateCodes": [code],
        "estateInformations": [
            {
                "id": int(erp["id"]),
                "code": code,
                "name": erp["name"],
            }
        ],
        "importSource": _PROFILE_TAG,
    }


def _counts_for_code(code: str, counts: dict[str, dict[int, int]]) -> tuple[int, int, int]:
    row = counts.get(code, {})
    return (
        int(row.get(1, 0)),
        int(row.get(2, 0)),
        int(row.get(3, 0)),
    )


def _building_fields_from_erp(erp: dict, *, design: int, building: int, completed: int) -> dict:
    code = _norm_code(erp["code"])
    name = _text(erp.get("name"), default=code)
    return {
        "code": code,
        "name": name[:120],
        "alias": _text(erp.get("alias"))[:120],
        "source": SOURCE_LABEL,
        "province": _text(erp.get("province_name"), default="湖南省")[:32],
        "city": _text(erp.get("city_name"), default="长沙市")[:32],
        "district": _text(erp.get("district_name"))[:32],
        "address": _text(erp.get("address"))[:255],
        "attr": _text(erp.get("attribute_name"), default="重点楼盘")[:32],
        "type": _text(erp.get("type_name"), default="毛坯")[:32],
        "company": _text(erp.get("store_name"))[:80],
        "creator": _text(erp.get("created_user_name"), default="system")[:80],
        "developer": _text(erp.get("developer"), default="长沙润湘置业开发有限公司")[:120],
        "property_company": _text(erp.get("property_management"), default="暂无资料")[:120],
        "price_per_sqm": _price_label(erp.get("average_selling_price")),
        "design_units": design,
        "building_units": building,
        "completed_units": completed,
        "enabled": int(erp.get("status") or 1) == 1,
        "detail_profile": json.dumps(_profile_for_erp(erp), ensure_ascii=False),
    }


async def run_import(*, postgres_url: str, xlsx_path: Path, dry_run: bool) -> dict[str, int]:
    import asyncpg

    codes = load_erp_unmatched_codes(xlsx_path)
    url = postgres_url.replace("postgresql+asyncpg://", "postgresql://")
    conn = await asyncpg.connect(url)
    try:
        project_rows = await conn.fetch(
            """
            select estate_information_code, project_status_id, count(*)::int as n
            from project_informations
            where status = 1
              and estate_information_code is not null
              and estate_information_code <> ''
            group by estate_information_code, project_status_id
            """
        )
        counts: dict[str, dict[int, int]] = defaultdict(lambda: defaultdict(int))
        for row in project_rows:
            est = _norm_code(row["estate_information_code"])
            pid = int(row["project_status_id"] or 0)
            counts[est][pid] += int(row["n"])

        erp_rows = await conn.fetch(
            """
            select id, code, name, alias, province_name, city_name, district_name, address,
                   status, attribute_name, type_name, developer, property_management,
                   average_selling_price, created_user_name, store_name
            from estate_informations
            where upper(trim(code)) = any($1::text[])
            """,
            codes,
        )
        erp_by_code = {_norm_code(r["code"]): dict(r) for r in erp_rows}

        existing = await conn.fetch(
            """
            select id, code, source, design_units, building_units, completed_units, detail_profile
            from estate_buildings
            """
        )
        by_code = {_norm_code(r["code"]): dict(r) for r in existing}

        stats = {
            "sheet_codes": len(codes),
            "found_in_estate_informations": len(erp_by_code),
            "missing_in_estate_informations": 0,
            "created": 0,
            "updated": 0,
            "unchanged": 0,
        }
        inserts: list[tuple] = []
        updates: list[tuple] = []

        for code in codes:
            erp = erp_by_code.get(code)
            if erp is None:
                stats["missing_in_estate_informations"] += 1
                continue
            design, building, completed = _counts_for_code(code, counts)
            fields = _building_fields_from_erp(
                erp, design=design, building=building, completed=completed
            )
            prev = by_code.get(code)
            if prev is None:
                item_id = str(uuid.uuid4())
                inserts.append(
                    (
                        item_id,
                        fields["code"],
                        fields["name"],
                        fields["alias"],
                        fields["source"],
                        fields["province"],
                        fields["city"],
                        fields["district"],
                        fields["address"],
                        fields["attr"],
                        fields["type"],
                        fields["company"],
                        fields["creator"],
                        fields["developer"],
                        fields["property_company"],
                        fields["price_per_sqm"],
                        fields["design_units"],
                        fields["building_units"],
                        fields["completed_units"],
                        fields["enabled"],
                        fields["detail_profile"],
                        "erp-unmatched-import",
                    )
                )
                stats["created"] += 1
                continue

            row = prev
            old_profile = row.get("detail_profile") if row else {}
            if isinstance(old_profile, str):
                try:
                    old_profile = json.loads(old_profile or "{}")
                except json.JSONDecodeError:
                    old_profile = {}
            new_profile = json.loads(fields["detail_profile"])
            old_counts = (
                int(row["design_units"] or 0),
                int(row["building_units"] or 0),
                int(row["completed_units"] or 0),
            )
            new_counts = (design, building, completed)
            if old_counts != new_counts or old_profile != new_profile:
                updates.append(
                    (
                        design,
                        building,
                        completed,
                        fields["detail_profile"],
                        prev["id"],
                    )
                )
                stats["updated"] += 1
            else:
                stats["unchanged"] += 1

        if not dry_run:
            if inserts:
                await conn.executemany(
                    """
                    insert into estate_buildings (
                      id, code, name, alias, source, province, city, district, address,
                      attr, type, company, creator, developer, property_company, price_per_sqm,
                      design_units, building_units, completed_units, enabled, detail_profile,
                      created_by, created_at, updated_at
                    ) values (
                      $1, $2, $3, $4, $5, $6, $7, $8, $9,
                      $10, $11, $12, $13, $14, $15, $16,
                      $17, $18, $19, $20, $21::json,
                      $22, now(), now()
                    )
                    """,
                    inserts,
                )
            if updates:
                await conn.executemany(
                    """
                    update estate_buildings
                    set design_units = $1,
                        building_units = $2,
                        completed_units = $3,
                        detail_profile = $4::json,
                        updated_at = now()
                    where id = $5
                    """,
                    updates,
                )
        return stats
    finally:
        await conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--xlsx",
        type=Path,
        required=True,
        help="楼盘管理-名称别名地址模糊关联-v3.xlsx",
    )
    parser.add_argument("--postgres-url", default=os.environ.get("POSTGRES_URL", ""))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if not args.postgres_url:
        print("POSTGRES_URL required", file=sys.stderr)
        raise SystemExit(2)
    stats = asyncio.run(
        run_import(
            postgres_url=args.postgres_url,
            xlsx_path=args.xlsx,
            dry_run=args.dry_run,
        )
    )
    print(json.dumps(stats, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()