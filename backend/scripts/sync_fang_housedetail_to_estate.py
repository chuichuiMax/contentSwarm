"""Sync housedetail_by_city JSON into PostgreSQL estate_buildings (房天下 rows only)."""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path

_PACKAGE = Path(__file__).resolve().parents[1] / "package"
_SYNC_MODULE = _PACKAGE / "yuxi" / "services" / "fang_housedetail_sync.py"
_spec = importlib.util.spec_from_file_location("fang_housedetail_sync", _SYNC_MODULE)
assert _spec and _spec.loader
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)
estate_update_from_housedetail = _mod.estate_update_from_housedetail


def load_deleted_loupan_ids(path: Path) -> set[str]:
    if not path.is_file():
        return set()
    data = json.loads(path.read_text(encoding="utf-8"))
    rows = data if isinstance(data, list) else data.get("items") or []
    return {str(row.get("id") or "") for row in rows if row.get("deleted") and row.get("id")}


def load_city_rows(data_dir: Path) -> list[dict]:
    rows: list[dict] = []
    for path in sorted(data_dir.glob("*.json")):
        if path.name.startswith("_"):
            continue
        city = path.stem
        for row in json.loads(path.read_text(encoding="utf-8")):
            if not row.get("id"):
                continue
            merged = dict(row)
            merged.setdefault("city", city)
            rows.append(merged)
    return rows


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=Path(r"C:\Users\10533\Desktop\楼盘\housedetail_by_city"),
    )
    parser.add_argument(
        "--loupan-list",
        type=Path,
        default=Path(r"C:\Users\10533\Desktop\楼盘\hunan-loupan.json"),
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Only print match stats; do not write updates payload file.",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=Path(r"C:\Users\10533\AppData\Local\Temp\housedetail_estate_updates.json"),
    )
    args = parser.parse_args()

    deleted = load_deleted_loupan_ids(args.loupan_list)
    prepared = []
    skipped_deleted = skipped_empty = 0
    for row in load_city_rows(args.data_dir):
        loupan_id = str(row["id"])
        if loupan_id in deleted:
            skipped_deleted += 1
            continue
        update = estate_update_from_housedetail(row)
        if update is None:
            skipped_empty += 1
            continue
        prepared.append({"code": f"F{loupan_id}", **update})

    payload = {
        "updates": prepared,
        "stats": {
            "updates": len(prepared),
            "skipped_deleted": skipped_deleted,
            "skipped_empty": skipped_empty,
            "deleted_ids": len(deleted),
        },
    }
    print(json.dumps(payload["stats"], ensure_ascii=False, indent=2))
    if args.dry_run:
        return
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    print(args.out)


if __name__ == "__main__":
    main()