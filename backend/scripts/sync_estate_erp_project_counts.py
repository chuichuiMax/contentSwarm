"""Link estate_buildings to ERP estate_informations and refresh project stage counts.

Uses the Excel sheet 「已关联」 (Fang loupan code -> ERP estate codes) and aggregates
active rows in project_informations by project_status_id:
  1 = 设计, 2 = 在建, 3 = 竣工
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import sys
from collections import defaultdict
from pathlib import Path

try:
    import openpyxl
except ImportError:
    openpyxl = None  # type: ignore[assignment]

_PROJECT_STATUS = {
    1: "design_units",
    2: "building_units",
    3: "completed_units",
}


def _norm_code(value: object) -> str:
    text = str(value or "").strip().upper()
    if not text:
        return ""
    return text


def load_fang_erp_map_from_xlsx(path: Path) -> dict[str, set[str]]:
    if openpyxl is None:
        raise RuntimeError("openpyxl required; pip install openpyxl")
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    if "已关联" not in wb.sheetnames:
        raise ValueError(f"missing sheet 已关联 in {path}")
    ws = wb["已关联"]
    rows = ws.iter_rows(values_only=True)
    header = next(rows)
    col = {str(h).strip(): i for i, h in enumerate(header) if h}
    fang_i = col.get("房天下编码")
    erp_i = col.get("ERP编码")
    if fang_i is None or erp_i is None:
        raise ValueError(f"expected columns 房天下编码/ERP编码, got {list(col.keys())}")
    out: dict[str, set[str]] = defaultdict(set)
    for row in rows:
        if not row:
            continue
        fang = _norm_code(row[fang_i] if fang_i < len(row) else "")
        erp = _norm_code(row[erp_i] if erp_i < len(row) else "")
        if not fang or not erp:
            continue
        out[fang].add(erp)
    wb.close()
    return dict(out)


def load_fang_erp_map(path: Path) -> dict[str, set[str]]:
    if path.suffix.lower() == ".json":
        raw = json.loads(path.read_text(encoding="utf-8"))
        return {k: set(v) for k, v in raw.items()}
    return load_fang_erp_map_from_xlsx(path)


def resolve_erp_codes(building_code: str, fang_map: dict[str, set[str]]) -> set[str]:
    code = _norm_code(building_code)
    if not code:
        return set()
    if code.startswith("L"):
        return {code}
    if code.startswith("F"):
        return set(fang_map.get(code, ()))
    # legacy: numeric fang id without F prefix
    if code.isdigit():
        return set(fang_map.get(f"F{code}", ()))
    return set()


async def run_sync(
    *,
    postgres_url: str,
    map_path: Path,
    dry_run: bool,
) -> dict[str, int]:
    import asyncpg

    fang_map = load_fang_erp_map(map_path)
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
            "select id, code, name from estate_informations where code is not null"
        )
        erp_by_code = {_norm_code(r["code"]): dict(r) for r in erp_rows}

        buildings = await conn.fetch(
            "select id, code, name, design_units, building_units, completed_units, detail_profile"
            " from estate_buildings"
        )

        stats = {
            "buildings": len(buildings),
            "mapped": 0,
            "updated": 0,
            "skipped_no_erp": 0,
        }

        updates: list[tuple] = []
        for b in buildings:
            erp_codes = resolve_erp_codes(str(b["code"]), fang_map)
            if not erp_codes:
                stats["skipped_no_erp"] += 1
                continue
            stats["mapped"] += 1
            design = building = completed = 0
            linked: list[dict] = []
            for erp_code in sorted(erp_codes):
                info = erp_by_code.get(erp_code)
                if info:
                    linked.append(
                        {
                            "id": int(info["id"]),
                            "code": erp_code,
                            "name": info["name"],
                        }
                    )
                for status_id in (1, 2, 3):
                    n = counts[erp_code].get(status_id, 0)
                    if status_id == 1:
                        design += n
                    elif status_id == 2:
                        building += n
                    elif status_id == 3:
                        completed += n

            profile = b["detail_profile"]
            if isinstance(profile, str):
                profile = json.loads(profile or "{}")
            if not isinstance(profile, dict):
                profile = {}
            profile = dict(profile)
            profile["erpEstateCodes"] = sorted(erp_codes)
            profile["estateInformations"] = linked

            old = (int(b["design_units"] or 0), int(b["building_units"] or 0), int(b["completed_units"] or 0))
            new = (design, building, completed)
            prev_profile = b["detail_profile"]
            if isinstance(prev_profile, str):
                try:
                    prev_profile = json.loads(prev_profile or "{}")
                except json.JSONDecodeError:
                    prev_profile = {}
            if old != new or profile != prev_profile:
                updates.append((design, building, completed, json.dumps(profile, ensure_ascii=False), b["id"]))
                stats["updated"] += 1

        if not dry_run and updates:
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
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--map",
        type=Path,
        required=True,
        help="Excel 已关联 sheet or JSON {fangCode: [erpCode,...]}",
    )
    parser.add_argument(
        "--postgres-url",
        default=os.environ.get("POSTGRES_URL", ""),
        help="Defaults to POSTGRES_URL env",
    )
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if not args.postgres_url:
        print("POSTGRES_URL required", file=sys.stderr)
        raise SystemExit(2)
    stats = asyncio.run(
        run_sync(
            postgres_url=args.postgres_url,
            map_path=args.map,
            dry_run=args.dry_run,
        )
    )
    print(json.dumps(stats, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()