#!/usr/bin/env python3
"""湖南房天下楼盘：列表合并 → 删除标记 → 详情 → 楼盘管理 → 户型图 → ERP 模糊匹配 Excel。

在测试机 api-dev 内运行（需 POSTGRES_URL；详情/户型遇验证码时传 --cdp-url）。

默认数据目录可用环境变量 HUNAN_LOUPAN_DATA（测试机示例：/srv/contentswarm/data/loupan）。
"""

from __future__ import annotations

import argparse
import asyncio
import importlib.util
import json
import os
import sys
import time
import uuid
from datetime import datetime
from pathlib import Path

APP_ROOT = Path(__file__).resolve().parents[1]
for p in (APP_ROOT, APP_ROOT / "package"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

_SCRAPE_LIST = APP_ROOT / "scripts" / "scrape_fang_city_loupan_list.py"
_SCRAPE_DETAIL = APP_ROOT / "scripts" / "scrape_fang_hunan_housedetail.py"
_HUXING = APP_ROOT / "scripts" / "download_fang_huxing_images.py"
_SYNC = APP_ROOT / "package" / "yuxi" / "services" / "fang_housedetail_sync.py"


def _load_module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _now_iso() -> str:
    return datetime.now().replace(microsecond=0).isoformat(sep=" ")


def _default_data_root() -> Path:
    env = os.environ.get("HUNAN_LOUPAN_DATA", "").strip()
    if env:
        return Path(env)
    win = Path(r"C:\Users\10533\Desktop\楼盘")
    if win.is_dir():
        return win
    return Path("/srv/contentswarm/data/loupan")


def load_loupan_list(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    return data if isinstance(data, list) else list(data.get("items") or [])


def save_loupan_list(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")


def step_list_merge(*, loupan_path: Path, delay: float, cities: list[str] | None) -> dict:
    mod = _load_module(_SCRAPE_LIST, "scrape_fang_city_loupan_list")
    by_id = {str(r["id"]): r for r in load_loupan_list(loupan_path) if r.get("id")}
    stats = {"cities": 0, "scraped": 0, "new": 0}
    city_map = mod.HUNAN_CITY_SLUGS
    if cities:
        city_map = {k: v for k, v in city_map.items() if k in cities}
    for city, slug in city_map.items():
        stats["cities"] += 1
        for row in mod.scrape_city_list(city_slug=slug, city_name=city, delay_sec=delay):
            lid = str(row["id"])
            stats["scraped"] += 1
            if lid in by_id:
                continue
            by_id[lid] = {**row, "added_at": _now_iso()}
            stats["new"] += 1
    save_loupan_list(loupan_path, list(by_id.values()))
    return stats


def step_mark_deleted(*, loupan_path: Path) -> dict:
    from yuxi.services.fang_loupan_list_rules import should_mark_deleted

    rows = load_loupan_list(loupan_path)
    stats = {"marked": 0, "already": 0}
    for row in rows:
        if row.get("deleted"):
            stats["already"] += 1
            continue
        if should_mark_deleted(price=row.get("price"), name=row.get("name")):
            row["deleted"] = True
            row["deleted_at"] = _now_iso()
            if not row.get("added_at"):
                row["added_at"] = row["deleted_at"]
            stats["marked"] += 1
    save_loupan_list(loupan_path, rows)
    return stats


def step_housedetail(
    *,
    loupan_path: Path,
    detail_dir: Path,
    delay: float,
    cdp_url: str,
    limit: int,
) -> dict:
    from yuxi.services.fang_loupan_list_rules import loupan_skip_ids, prune_housedetail_done

    mod = _load_module(_SCRAPE_DETAIL, "scrape_fang_hunan_housedetail")
    all_rows = load_loupan_list(loupan_path)
    skip_ids = loupan_skip_ids(all_rows)
    items = [r for r in all_rows if str(r.get("id") or "") not in skip_ids]
    if limit:
        items = items[:limit]
    detail_dir.mkdir(parents=True, exist_ok=True)
    checkpoint = detail_dir / "_pipeline_housedetail_done.json"
    done = mod.load_checkpoint(checkpoint)
    done, pruned_done = prune_housedetail_done(done, skip_ids)
    if pruned_done:
        mod.save_checkpoint(checkpoint, done)
    by_city: dict[str, list[dict]] = {}
    for fp in detail_dir.glob("*.json"):
        if fp.name.startswith("_"):
            continue
        by_city[fp.stem] = json.loads(fp.read_text(encoding="utf-8"))

    fetcher = None
    if cdp_url:
        try:
            hux = _load_module(_HUXING, "download_fang_huxing_images")
            fetcher = hux.BrowserFetcher(
                profile_dir=detail_dir / ".fang_browser_profile",
                headed=False,
                captcha_wait_sec=120.0,
                cdp_url=cdp_url,
            )
            fetcher.__enter__()
        except ModuleNotFoundError as exc:
            if "playwright" not in str(exc).lower():
                raise
            print(
                "playwright 未安装，housedetail 回退 urllib（易遇验证码）；"
                "请在 api-dev 执行: uv pip install playwright",
                flush=True,
            )
            fetcher = None
            cdp_url = ""

    def get_html(url: str) -> str:
        if fetcher:
            return fetcher.get_html(url)
        return mod.fetch_html(url)

    stats = {"ok": 0, "fail": 0, "skip": 0, "pruned_from_checkpoint": pruned_done}
    fail_log = detail_dir / "_pipeline_housedetail_fail.jsonl"
    try:
        for item in items:
            lid = str(item["id"])
            if lid in skip_ids:
                continue
            if lid in done:
                stats["skip"] += 1
                continue
            city = item.get("city") or "未知"
            list_url = str(item.get("url") or "")
            url = mod.housedetail_url(list_url, lid)
            try:
                detail_html = get_html(url)
                row = mod.parse_housedetail_html(
                    detail_html, source_url=url, fallback_name=item.get("name", "")
                )
                alias = ""
                if list_url:
                    try:
                        list_html = get_html(list_url)
                        alias = mod.parse_alias_html(list_html) or mod.parse_alias_html(detail_html)
                    except Exception:
                        alias = mod.parse_alias_html(detail_html)
                record = mod.format_record(
                    {**row, "id": lid, "city": city, "list_url": list_url, "别名": alias}
                )
                record["tags"] = str(item.get("tags") or "")
                by_city.setdefault(city, [])
                replaced = False
                for i, old in enumerate(by_city[city]):
                    if str(old.get("id")) == lid:
                        by_city[city][i] = record
                        replaced = True
                        break
                if not replaced:
                    by_city[city].append(record)
                done.add(lid)
                stats["ok"] += 1
            except Exception as exc:  # noqa: BLE001
                stats["fail"] += 1
                with fail_log.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps({"id": lid, "error": str(exc)}, ensure_ascii=False) + "\n")
            if stats["ok"] % 10 == 0:
                mod.write_city_files(detail_dir, by_city)
                mod.save_checkpoint(checkpoint, done)
            time.sleep(delay)
    finally:
        if fetcher:
            fetcher.__exit__(None, None, None)
    mod.write_city_files(detail_dir, by_city)
    mod.save_checkpoint(checkpoint, done)
    return stats


def _merge_list_row_for_import(detail_row: dict, list_row: dict | None) -> dict:
    """详情页被拦截时，用名单上的名称/地址补全，便于 import-estate 落库。"""
    if not list_row:
        return detail_row
    merged = dict(detail_row)
    if not str(merged.get("楼盘名称") or "").strip() and list_row.get("name"):
        merged["楼盘名称"] = list_row["name"]
    if not str(merged.get("楼盘地址") or "").strip() and list_row.get("address"):
        merged["楼盘地址"] = list_row["address"]
    if not str(merged.get("city") or "").strip() and list_row.get("city"):
        merged["city"] = list_row["city"]
    return merged


async def step_import_estate(*, loupan_path: Path, detail_dir: Path, dry_run: bool) -> dict:
    from yuxi.services.fang_loupan_list_rules import loupan_skip_ids

    sync = _load_module(_SYNC, "fang_housedetail_sync")
    loupan_rows = load_loupan_list(loupan_path)
    loupan_by_id = {str(r["id"]): r for r in loupan_rows if r.get("id")}
    skip_ids = loupan_skip_ids(loupan_rows)
    rows: list[dict] = []
    for fp in sorted(detail_dir.glob("*.json")):
        if fp.name.startswith("_"):
            continue
        for row in json.loads(fp.read_text(encoding="utf-8")):
            if str(row.get("id")) in skip_ids:
                continue
            merged = _merge_list_row_for_import(row, loupan_by_id.get(str(row.get("id") or "")))
            update = sync.estate_update_from_housedetail(merged)
            if update is None:
                continue
            rows.append({"code": f"F{row['id']}", **update, "source": "房天下", "province": "湖南省"})

    import asyncpg

    url = os.environ.get("POSTGRES_URL", "").replace("postgresql+asyncpg://", "postgresql://")
    if not url:
        raise SystemExit("POSTGRES_URL required for import-estate")
    conn = await asyncpg.connect(url)
    stats = {"candidates": len(rows), "inserted": 0, "skipped": 0}
    try:
        codes = {r["code"] for r in await conn.fetch("select code from estate_buildings")}
        names = {r["name"] for r in await conn.fetch("select name from estate_buildings")}
        for row in rows:
            if row["code"] in codes or row["name"] in names:
                stats["skipped"] += 1
                continue
            if dry_run:
                stats["inserted"] += 1
                continue
            profile = json.dumps(row.pop("detail_profile", {}), ensure_ascii=False)
            await conn.execute(
                """
                insert into estate_buildings (
                  id, code, name, alias, source, province, city, district, address,
                  attr, type, company, creator, developer, property_company, price_per_sqm,
                  design_units, building_units, completed_units, enabled, detail_profile,
                  created_by, created_at, updated_at
                ) values (
                  $1,$2,$3,$4,$5,$6,$7,$8,$9,
                  $10,$11,'','',$12,$13,$14,
                  $15,$16,$17,true,$18::json,
                  'hunan-pipeline',now(),now()
                )
                """,
                str(uuid.uuid4()),
                row["code"],
                row["name"],
                row.get("alias") or "",
                row["source"],
                row.get("province") or "湖南省",
                row.get("city") or "长沙市",
                row.get("district") or "",
                row.get("address") or "",
                row.get("attr") or "重点楼盘",
                row.get("type") or "毛坯",
                row.get("developer") or "",
                row.get("property_company") or "暂无资料",
                row.get("price_per_sqm") or "",
                int(row.get("design_units") or 0),
                int(row.get("building_units") or 0),
                int(row.get("completed_units") or 0),
                profile,
            )
            stats["inserted"] += 1
    finally:
        await conn.close()
    return stats


def step_huxing_download(
    *,
    loupan_path: Path,
    huxing_root: Path,
    delay: float,
    cdp_url: str,
    limit: int,
) -> dict:
    if not cdp_url:
        raise SystemExit("step huxing requires --cdp-url when Fang blocks robots")
    try:
        import playwright  # noqa: F401
    except ModuleNotFoundError as exc:
        raise SystemExit("step huxing requires: uv pip install playwright") from exc
    hux = _load_module(_HUXING, "download_fang_huxing_images")
    deleted = hux.load_deleted_loupan_ids(loupan_path)
    rows = [r for r in load_loupan_list(loupan_path) if not r.get("deleted")]
    if limit:
        rows = rows[:limit]
    by_city: dict[str, list[dict]] = {}
    for row in rows:
        by_city.setdefault(str(row.get("city") or "未知"), []).append(
            {"id": row["id"], "list_url": row.get("url") or ""}
        )
    stats_all: dict[str, dict] = {}
    with hux.BrowserFetcher(
        profile_dir=huxing_root / ".fang_browser_profile",
        headed=False,
        captcha_wait_sec=120.0,
        cdp_url=cdp_url,
    ) as browser:
        for city, city_rows in sorted(by_city.items()):
            out_dir = huxing_root / city
            batch, stop = hux.run_city_batch(
                browser,
                city=city,
                rows=city_rows,
                output_dir=out_dir,
                input_label=str(loupan_path),
                delay=delay,
                fetch_detail=False,
                continue_on_captcha=False,
                deleted_ids=deleted,
            )
            stats_all[city] = batch
            if stop:
                break
    return {"cities": stats_all}


def _huxing_title_from_stem(stem: str) -> str:
    import re

    text = (stem or "").strip()
    matched = re.match(r"^\d+[_-](.+)$", text)
    return matched.group(1).strip() if matched else text


def _huxing_image_files(img_dir: Path) -> list[tuple[Path, str]]:
    """Return (path, display_title) ordered by manifest when present."""
    allowed = {".jpg", ".jpeg", ".png", ".webp"}
    manifest_path = img_dir / "_manifest.json"
    if manifest_path.is_file():
        try:
            payload = json.loads(manifest_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            payload = {}
        ordered: list[tuple[Path, str]] = []
        for item in payload.get("items") or []:
            file_name = str(item.get("file") or "").strip()
            if not file_name:
                continue
            path = img_dir / file_name
            if not path.is_file() or path.suffix.lower() not in allowed:
                continue
            title = str(item.get("title") or "").strip() or _huxing_title_from_stem(path.stem)
            ordered.append((path, title))
        if ordered:
            return ordered
    files = sorted(p for p in img_dir.iterdir() if p.suffix.lower() in allowed)
    return [(path, _huxing_title_from_stem(path.stem)) for path in files]


def _guess_image_content_type(path: Path) -> str:
    import mimetypes

    guessed, _ = mimetypes.guess_type(path.name)
    return guessed or "image/jpeg"


async def step_huxing_apply_db(*, loupan_path: Path, huxing_root: Path, dry_run: bool) -> dict:
    from yuxi.services.estate_building_service import floor_plan_unit

    import asyncpg

    url = os.environ.get("POSTGRES_URL", "").replace("postgresql+asyncpg://", "postgresql://")
    conn = await asyncpg.connect(url)
    from yuxi.storage.minio import get_minio_client

    storage = get_minio_client()
    stats = {"buildings": 0, "images": 0, "skipped_no_building": 0, "skipped_no_folder": 0, "skipped_deleted": 0}
    try:
        for row in load_loupan_list(loupan_path):
            if row.get("deleted"):
                stats["skipped_deleted"] += 1
                continue
            lid = str(row["id"])
            code = f"F{lid}"
            building = await conn.fetchrow(
                "select id, floor_plans from estate_buildings where code = $1", code
            )
            if building is None:
                stats["skipped_no_building"] += 1
                continue
            city = str(row.get("city") or "未知")
            img_dir = huxing_root / city / lid
            if not img_dir.is_dir():
                stats["skipped_no_folder"] += 1
                continue
            file_rows = _huxing_image_files(img_dir)
            if not file_rows:
                continue
            plans: list[dict] = []
            for index, (path, title) in enumerate(file_rows, start=1):
                data = path.read_bytes()
                object_name = f"estate-huxing/{building['id']}/{index:02d}{path.suffix.lower()}"
                if not dry_run:
                    await storage.aupload_file(
                        "public",
                        object_name,
                        data,
                        content_type=_guess_image_content_type(path),
                    )
                plans.append(
                    floor_plan_unit(index=index, title=title, image=f"/public/{object_name}")
                )
                stats["images"] += 1
            if not dry_run and plans:
                await conn.execute(
                    "update estate_buildings set floor_plans = $1::json, updated_at = now() where id = $2",
                    json.dumps(plans, ensure_ascii=False),
                    building["id"],
                )
            stats["buildings"] += 1
    finally:
        await conn.close()
    return stats


async def step_match_excel(*, detail_dir: Path, excel_out: Path) -> dict:
    from yuxi.services.fang_erp_fuzzy_match import city_key, match_fang_to_erp, write_match_excel

    import asyncpg

    fang_rows: list[dict] = []
    for fp in sorted(detail_dir.glob("*.json")):
        if fp.name.startswith("_"):
            continue
        for row in json.loads(fp.read_text(encoding="utf-8")):
            lid = str(row.get("id") or "")
            fang_rows.append(
                {
                    "code": f"F{lid}",
                    "city": row.get("city") or fp.stem,
                    "name": row.get("楼盘名称"),
                    "alias": row.get("别名"),
                    "address": row.get("楼盘地址"),
                    "tags": row.get("tags") or "",
                }
            )

    url = os.environ.get("POSTGRES_URL", "").replace("postgresql+asyncpg://", "postgresql://")
    conn = await asyncpg.connect(url)
    skip_codes: set[str] = set()
    try:
        for row in await conn.fetch("select code, detail_profile from estate_buildings where code like 'F%'"):
            profile = row["detail_profile"]
            if isinstance(profile, str):
                profile = json.loads(profile or "{}")
            if isinstance(profile, dict) and profile.get("erpEstateCodes"):
                skip_codes.add(str(row["code"]))
        erp_rows = [
            dict(r)
            for r in await conn.fetch(
                """
                select id, code, name, alias, city_name, district_name, address
                from estate_informations where status = 1
                """
            )
            if city_key(str(r["city_name"] or "")) in {city_key(x.get("city", "")) for x in fang_rows}
        ]
    finally:
        await conn.close()

    linked, f_unmatched, e_unmatched = match_fang_to_erp(fang_rows, erp_rows, skip_fang_codes=skip_codes)
    excel_out.parent.mkdir(parents=True, exist_ok=True)
    write_match_excel(excel_out, linked=linked, fang_unmatched=f_unmatched, erp_unmatched=e_unmatched)
    return {"linked": len(linked), "fang_unmatched": len(f_unmatched), "erp_unmatched": len(e_unmatched)}


def main() -> None:
    root = _default_data_root()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--data-root",
        type=Path,
        default=root,
        help="hunan-loupan.json / housedetail_by_city / huxing_images 根目录",
    )
    parser.add_argument(
        "--steps",
        default="list,mark-deleted",
        help="逗号分隔: list,mark-deleted,housedetail,import-estate,huxing,huxing-db,match-excel",
    )
    parser.add_argument("--delay", type=float, default=0.6)
    parser.add_argument("--cdp-url", default=os.environ.get("FANG_CDP_URL", ""))
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument(
        "--cities",
        default="",
        help="仅抓取指定城市（逗号分隔），默认湖南全省",
    )
    args = parser.parse_args()
    city_filter = [c.strip() for c in args.cities.split(",") if c.strip()] or None

    loupan_path = args.data_root / "hunan-loupan.json"
    detail_dir = args.data_root / "housedetail_by_city"
    huxing_root = args.data_root / "huxing_images"
    excel_out = args.data_root / "楼盘管理-房天下ERP模糊关联-pipeline.xlsx"

    steps = [s.strip() for s in args.steps.split(",") if s.strip()]
    report: dict = {"steps": steps, "results": {}}

    if "list" in steps:
        report["results"]["list"] = step_list_merge(
            loupan_path=loupan_path, delay=args.delay, cities=city_filter
        )
    if "mark-deleted" in steps:
        report["results"]["mark-deleted"] = step_mark_deleted(loupan_path=loupan_path)
    if "housedetail" in steps:
        report["results"]["housedetail"] = step_housedetail(
            loupan_path=loupan_path,
            detail_dir=detail_dir,
            delay=args.delay,
            cdp_url=args.cdp_url,
            limit=args.limit,
        )
    if "import-estate" in steps:
        report["results"]["import-estate"] = asyncio.run(
            step_import_estate(loupan_path=loupan_path, detail_dir=detail_dir, dry_run=args.dry_run)
        )
    if "huxing" in steps:
        report["results"]["huxing"] = step_huxing_download(
            loupan_path=loupan_path,
            huxing_root=huxing_root,
            delay=args.delay,
            cdp_url=args.cdp_url,
            limit=args.limit,
        )
    if "huxing-db" in steps:
        report["results"]["huxing-db"] = asyncio.run(
            step_huxing_apply_db(loupan_path=loupan_path, huxing_root=huxing_root, dry_run=args.dry_run)
        )
    if "match-excel" in steps:
        report["results"]["match-excel"] = asyncio.run(
            step_match_excel(detail_dir=detail_dir, excel_out=excel_out)
        )

    meta_path = args.data_root / "_pipeline_last_run.json"
    meta_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()