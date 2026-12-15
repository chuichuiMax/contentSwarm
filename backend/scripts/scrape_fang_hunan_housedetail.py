"""Fetch Fang.com housedetail fields for Hunan loupan list, grouped by city JSON files."""

from __future__ import annotations

import argparse
import json
import re
import time
import urllib.error
import urllib.request
from collections import defaultdict
from pathlib import Path

from bs4 import BeautifulSoup

FIELD_KEYS = [
    "参考价格",
    "楼盘概况单价",
    "楼盘概况总价",
    "开发商",
    "装修状况",
    "楼盘地址",
    "销售状态",
    "开盘时间",
    "交房时间",
    "占地面积",
    "建筑面积",
    "容积率",
    "总户数",
    "楼栋总数",
    "物业公司",
    "物业费",
    "楼层状况",
]

USER_AGENT = "Mozilla/5.0"


def _norm_label(text: str) -> str:
    return re.sub(r"\s+", "", text.replace("\u3000", "")).replace("：", "").replace(":", "")


def _clean_value(text: str) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"\[.*?\]$", "", text).strip()
    return text


def _split_price_line(line: str) -> tuple[str, str]:
    line = line.strip()
    if "：" in line:
        _, rest = line.split("：", 1)
    elif ":" in line:
        _, rest = line.split(":", 1)
    else:
        rest = line
    rest = re.split(r"该价格为|此处|（", rest)[0].strip()
    return rest


def _trim_alias_value(raw: str) -> str:
    raw = raw.strip()
    raw = re.split(r"\d+\.\d+/\d+分|查看评分", raw, maxsplit=1)[0]
    return raw.strip(" ，,")


def parse_alias_html(html: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    for el in soup.select(".h1_label, .lpbt .h1_label, .h1-label, .lpbt span"):
        text = el.get_text(" ", strip=True)
        if "别名" not in text:
            continue
        val = _trim_alias_value(re.sub(r"^别名[：:\s]*", "", text))
        if val:
            return val
    for block in soup.select(".lpbt, .tit_con"):
        text = block.get_text(" ", strip=True)
        if "别名" not in text:
            continue
        match = re.search(r"别名[：:]\s*(.+?)(?:\d+\.\d+/\d+分|查看评分|$)", text)
        if match:
            val = _trim_alias_value(match.group(1))
            if val:
                return val
    match = re.search(r"别名[：:]\s*([^<\"]+?)(?:\d+\.\d+/\d+分|查看评分|</|$)", html)
    if match:
        val = _trim_alias_value(match.group(1))
        if val:
            return val
    match = re.search(r"别名[：:]\s*([^<\n]+)", html)
    return _trim_alias_value(match.group(1)) if match else ""


def parse_housedetail_html(html: str, *, source_url: str, fallback_name: str = "") -> dict:
    soup = BeautifulSoup(html, "html.parser")
    record: dict[str, str] = {k: "" for k in FIELD_KEYS}
    record["source_url"] = source_url

    h1 = soup.select_one(".lpbt h1 a, h1 a")
    record["楼盘名称"] = (h1.get_text(strip=True) if h1 else "") or fallback_name

    price_root = soup.select_one('.main-info-price[data-index="0"]') or soup.select_one(
        ".main-info-price"
    )
    if price_root:
        for ref in price_root.select(".price_line"):
            text = _clean_value(ref.get_text(" ", strip=True))
            if "楼盘概况" in text:
                continue
            record["参考价格"] = text
            break

    for line in soup.select(".main-info-price .price_line"):
        text = line.get_text(" ", strip=True)
        if "楼盘概况单价" in text:
            record["楼盘概况单价"] = _split_price_line(text)
        elif "楼盘概况总价" in text:
            record["楼盘概况总价"] = _split_price_line(text)

    def pick_from_ul(ul) -> dict[str, str]:
        out: dict[str, str] = {}
        if not ul:
            return out
        for li in ul.select("li"):
            left = li.select_one(".list-left")
            right = li.select_one(".list-right, .list-right-text, .list-right-floor")
            if not left or not right:
                continue
            key = _norm_label(left.get_text(" ", strip=True))
            val = _clean_value(right.get_text(" ", strip=True))
            out[key] = val
        return out

    basic_ul = soup.select_one('ul.list.showOperastions[data-index="0"]') or soup.select_one(
        "ul.list.clearfix.showOperastions"
    )
    basic = pick_from_ul(basic_ul)

    for block in soup.select(".main-item"):
        h3 = block.select_one("h3")
        title = h3.get_text(strip=True) if h3 else ""
        if "销售信息" in title or "售楼信息" in title:
            sale = pick_from_ul(block.select_one("ul.list"))
            basic.update(sale)
        if "小区规划" in title or "项目规划" in title:
            plan_ul = block.select_one('ul[data-index="0"].showOperastions') or block.select_one(
                "ul.list"
            )
            basic.update(pick_from_ul(plan_ul))

    mapping = {
        "开发商": "开发商",
        "装修状况": "装修状况",
        "楼盘地址": "楼盘地址",
        "销售状态": "销售状态",
        "开盘时间": "开盘时间",
        "交房时间": "交房时间",
        "占地面积": "占地面积",
        "建筑面积": "建筑面积",
        "容积率": "容积率",
        "总户数": "总户数",
        "楼栋总数": "楼栋总数",
        "物业公司": "物业公司",
        "物业费": "物业费",
        "楼层状况": "楼层状况",
    }
    for src, dst in mapping.items():
        if src in basic:
            record[dst] = basic[src]

    if record["装修状况"] and ":" in record["装修状况"]:
        record["装修状况"] = record["装修状况"].split(":")[-1].strip()

    if not record["物业费"] and basic.get("物业费描述"):
        record["物业费"] = basic["物业费描述"]
    if record["物业费"]:
        record["物业费"] = re.split(r"此处|（", record["物业费"])[0].strip()

    record["楼层状况"] = record["楼层状况"].rstrip("。.")
    record["别名"] = parse_alias_html(html)

    return record


def format_record(row: dict) -> dict:
    """Stable key order; ensure ``id`` is always present."""
    loupan_id = str(row.get("id") or "")
    if not loupan_id:
        m = re.search(r"/loupan/(\d+)/", row.get("source_url") or row.get("list_url") or "")
        if m:
            loupan_id = m.group(1)
    out: dict[str, str] = {
        "id": loupan_id,
        "city": str(row.get("city") or ""),
        "楼盘名称": str(row.get("楼盘名称") or ""),
        "别名": str(row.get("别名") or ""),
    }
    for key in FIELD_KEYS:
        out[key] = str(row.get(key) or "")
    out["source_url"] = str(row.get("source_url") or "")
    out["list_url"] = str(row.get("list_url") or "")
    return out


def housedetail_url(list_url: str, loupan_id: str) -> str:
    base = list_url.split("/loupan/")[0]
    return f"{base}/loupan/{loupan_id}/housedetail.htm"


def fetch_html(url: str, *, timeout: float = 30.0, retries: int = 3) -> str:
    last_err: Exception | None = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            raw = urllib.request.urlopen(req, timeout=timeout).read()
            if raw.lstrip()[:15].lower().startswith(b"<!doctype html"):
                head = raw[:4096].decode("ascii", errors="ignore").lower()
                if 'charset="utf-8"' in head or "charset=utf-8" in head:
                    return raw.decode("utf-8")
            for enc in ("gb18030", "gbk", "utf-8"):
                try:
                    text = raw.decode(enc)
                except UnicodeDecodeError:
                    continue
                if "list-left" in text or "main-item" in text:
                    return text
            return raw.decode("utf-8", errors="replace")
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last_err = exc
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"fetch failed: {url}") from last_err


def load_checkpoint(path: Path) -> set[str]:
    if not path.is_file():
        return set()
    return set(json.loads(path.read_text(encoding="utf-8")))


def save_checkpoint(path: Path, done: set[str]) -> None:
    path.write_text(json.dumps(sorted(done), ensure_ascii=False), encoding="utf-8")


def row_needs_refill(row: dict) -> bool:
    return not str(row.get("开发商") or "").strip() and not str(row.get("楼盘地址") or "").strip()


def write_city_json(path: Path, rows: list[dict]) -> None:
    path.write_text(
        json.dumps([format_record(r) for r in rows], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def write_city_files(output_dir: Path, by_city: dict[str, list[dict]]) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    for city, rows in by_city.items():
        out = output_dir / f"{city}.json"
        payload = [format_record(r) for r in rows]
        out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def rebuild_skeleton_city_files(input_path: Path, output_dir: Path) -> dict[str, int]:
    """Rebuild per-city JSON from loupan list; merge any existing rows by id."""
    existing_by_id: dict[str, dict] = {}
    if output_dir.is_dir():
        for fp in output_dir.glob("*.json"):
            if fp.name.startswith("_"):
                continue
            try:
                for row in json.loads(fp.read_text(encoding="utf-8")):
                    lid = str(row.get("id") or "")
                    if lid:
                        existing_by_id[lid] = row
            except json.JSONDecodeError:
                continue

    items = json.loads(input_path.read_text(encoding="utf-8"))
    by_city: dict[str, list[dict]] = defaultdict(list)
    for item in items:
        if item.get("deleted"):
            continue
        loupan_id = str(item["id"])
        city = str(item.get("city") or "未知")
        list_url = str(item.get("url") or "")
        if loupan_id in existing_by_id:
            by_city[city].append(format_record(existing_by_id[loupan_id]))
            continue
        by_city[city].append(
            format_record(
                {
                    "id": loupan_id,
                    "city": city,
                    "楼盘名称": str(item.get("name") or ""),
                    "list_url": list_url,
                    "source_url": housedetail_url(list_url, loupan_id) if list_url else "",
                }
            )
        )
    write_city_files(output_dir, by_city)
    return {c: len(v) for c, v in sorted(by_city.items())}


def refill_city_files(
    *,
    data_dir: Path,
    delay: float,
    limit: int,
    only_missing: bool,
    cdp_url: str,
    headed: bool,
    captcha_wait_sec: float,
    profile_dir: Path,
    checkpoint: Path,
    fail_log: Path,
    deleted_ids: set[str] | None = None,
) -> None:
    from download_fang_huxing_images import BrowserFetcher

    done = load_checkpoint(checkpoint)
    city_paths = sorted(
        p for p in data_dir.glob("*.json") if not p.name.startswith("_")
    )
    stats = {"ok": 0, "skipped": 0, "skipped_deleted": 0, "failed": 0}
    if deleted_ids:
        print(f"跳过已删除楼盘 {len(deleted_ids)} 条（不抓取 housedetail）", flush=True)

    def fetch_pair(browser: BrowserFetcher | None, list_url: str, loupan_id: str) -> tuple[str, str]:
        detail_url = housedetail_url(list_url, loupan_id)
        if browser:
            detail_html = browser.get_html(detail_url)
            list_html = browser.get_html(list_url)
            return detail_html, list_html
        return fetch_html(detail_url), fetch_html(list_url)

    with BrowserFetcher(
        profile_dir=profile_dir,
        headed=headed,
        captcha_wait_sec=captcha_wait_sec,
        cdp_url=cdp_url,
    ) as browser:
        for city_path in city_paths:
            city = city_path.stem
            rows: list[dict] = json.loads(city_path.read_text(encoding="utf-8"))
            refills_this_city = 0
            print(f"=== 补齐: {city} ({len(rows)} 条) ===", flush=True)
            for idx, row in enumerate(rows, start=1):
                loupan_id = str(row.get("id") or "")
                if not loupan_id:
                    continue
                if deleted_ids and loupan_id in deleted_ids:
                    stats["skipped_deleted"] += 1
                    continue
                if loupan_id in done:
                    missing_alias = not str(row.get("别名") or "").strip()
                    if not missing_alias and (
                        not only_missing or not row_needs_refill(row)
                    ):
                        stats["skipped"] += 1
                        continue
                if only_missing and not row_needs_refill(row) and str(row.get("别名") or "").strip():
                    stats["skipped"] += 1
                    continue
                if limit and refills_this_city >= limit:
                    stats["skipped"] += 1
                    continue

                list_url = str(row.get("list_url") or "").strip()
                if not list_url:
                    stats["failed"] += 1
                    continue
                detail_url = housedetail_url(list_url, loupan_id)
                try:
                    detail_html, list_html = fetch_pair(browser, list_url, loupan_id)
                    parsed = parse_housedetail_html(
                        detail_html,
                        source_url=detail_url,
                        fallback_name=str(row.get("楼盘名称") or ""),
                    )
                    alias = parse_alias_html(list_html) or parse_alias_html(detail_html)
                    merged = format_record(
                        {
                            **row,
                            **parsed,
                            "id": loupan_id,
                            "city": row.get("city") or city,
                            "list_url": list_url,
                            "别名": alias,
                        }
                    )
                    rows[idx - 1] = merged
                    done.add(loupan_id)
                    stats["ok"] += 1
                    refills_this_city += 1
                except Exception as exc:  # noqa: BLE001
                    stats["failed"] += 1
                    fail_log.parent.mkdir(parents=True, exist_ok=True)
                    with fail_log.open("a", encoding="utf-8") as f:
                        f.write(
                            json.dumps(
                                {
                                    "id": loupan_id,
                                    "city": city,
                                    "url": detail_url,
                                    "error": str(exc),
                                },
                                ensure_ascii=False,
                            )
                            + "\n"
                        )

                if idx % 15 == 0 or loupan_id in done:
                    write_city_json(city_path, rows)
                    save_checkpoint(checkpoint, done)

                print(
                    f"[{city}] [{idx}/{len(rows)}] {loupan_id} "
                    f"ok={stats['ok']} skip={stats['skipped']} fail={stats['failed']}",
                    flush=True,
                )
                time.sleep(delay)
            write_city_json(city_path, rows)

    meta = {
        "mode": "refill_existing",
        "data_dir": str(data_dir),
        **stats,
        "done_ids": len(done),
    }
    (data_dir / "_refill_meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(meta, ensure_ascii=False, indent=2), flush=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--input",
        type=Path,
        default=Path(r"C:\Users\10533\Desktop\楼盘\hunan-loupan.json"),
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path(r"C:\Users\10533\Desktop\楼盘\housedetail_by_city"),
    )
    parser.add_argument(
        "--rebuild-skeleton",
        action="store_true",
        help="Rebuild city JSON files from --input; merge existing rows by id.",
    )
    parser.add_argument(
        "--refill-existing",
        action="store_true",
        help="Update JSON files already in --output-dir (id + list_url required).",
    )
    parser.add_argument(
        "--only-missing",
        action="store_true",
        default=True,
        help="Only refill rows without 开发商/楼盘地址 (default: on).",
    )
    parser.add_argument(
        "--refill-all",
        action="store_true",
        help="Refetch every row even if fields are populated.",
    )
    parser.add_argument("--cdp-url", default="", help="Chrome CDP, e.g. http://127.0.0.1:9222")
    parser.add_argument("--headed", action="store_true")
    parser.add_argument("--captcha-wait-sec", type=float, default=120.0)
    parser.add_argument(
        "--profile-dir",
        type=Path,
        default=Path(r"C:\Users\10533\Desktop\楼盘\.fang_browser_profile"),
    )
    parser.add_argument("--delay", type=float, default=0.35)
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--checkpoint", type=Path, default=None)
    args = parser.parse_args()

    only_missing = not args.refill_all

    if args.rebuild_skeleton:
        counts = rebuild_skeleton_city_files(args.input, args.output_dir)
        print(json.dumps({"rebuild": counts, "total": sum(counts.values())}, ensure_ascii=False, indent=2))
        return

    if args.refill_existing:
        if not args.cdp_url:
            parser.error("--refill-existing requires --cdp-url (Fang blocks plain HTTP).")
        from download_fang_huxing_images import load_deleted_loupan_ids

        checkpoint = args.checkpoint or (args.output_dir / "_refill_housedetail_done_ids.json")
        fail_log = args.output_dir / "_refill_failures.jsonl"
        refill_city_files(
            data_dir=args.output_dir,
            delay=args.delay,
            limit=args.limit,
            only_missing=only_missing,
            cdp_url=args.cdp_url,
            headed=args.headed,
            captcha_wait_sec=args.captcha_wait_sec,
            profile_dir=args.profile_dir,
            checkpoint=checkpoint,
            fail_log=fail_log,
            deleted_ids=load_deleted_loupan_ids(args.input),
        )
        return

    checkpoint = args.checkpoint or (args.output_dir / "_checkpoint_done_ids.json")
    fail_log = args.output_dir / "_fetch_failures.jsonl"

    items = json.loads(args.input.read_text(encoding="utf-8"))
    if args.limit:
        items = items[: args.limit]

    from yuxi.services.fang_loupan_list_rules import loupan_skip_ids, prune_housedetail_done

    skip_ids = loupan_skip_ids(items if isinstance(items, list) else [])
    done = load_checkpoint(checkpoint)
    done, pruned_done = prune_housedetail_done(done, skip_ids)
    if pruned_done:
        save_checkpoint(checkpoint, done)
        print(f"进度 checkpoint 已剔除 mark-deleted 楼盘 id {pruned_done} 条", flush=True)
    by_city: dict[str, list[dict]] = defaultdict(list)

    if args.output_dir.is_dir():
        for fp in args.output_dir.glob("*.json"):
            if fp.name.startswith("_"):
                continue
            try:
                by_city[fp.stem] = json.loads(fp.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                pass

    fetcher = None
    if args.cdp_url:
        from download_fang_huxing_images import BrowserFetcher

        fetcher = BrowserFetcher(
            profile_dir=args.profile_dir,
            headed=args.headed,
            captcha_wait_sec=args.captcha_wait_sec,
            cdp_url=args.cdp_url,
        )
        fetcher.__enter__()

    total = len(items)

    def get_html(url: str) -> str:
        if fetcher:
            return fetcher.get_html(url)
        return fetch_html(url)

    try:
        for i, item in enumerate(items, start=1):
            loupan_id = str(item["id"])
            if loupan_id in skip_ids:
                continue
            if loupan_id in done:
                continue
            city = item.get("city") or "未知"
            list_url = item.get("url", "")
            url = housedetail_url(list_url, loupan_id)
            try:
                detail_html = get_html(url)
                row = parse_housedetail_html(
                    detail_html, source_url=url, fallback_name=item.get("name", "")
                )
                alias = ""
                if list_url:
                    try:
                        list_html = get_html(list_url)
                        alias = parse_alias_html(list_html) or parse_alias_html(detail_html)
                    except Exception:
                        alias = parse_alias_html(detail_html)
                row = format_record(
                    {
                        **row,
                        "id": loupan_id,
                        "city": city,
                        "list_url": list_url,
                        "别名": alias,
                    }
                )
                by_city[city].append(row)
                done.add(loupan_id)
            except Exception as exc:  # noqa: BLE001
                fail_log.parent.mkdir(parents=True, exist_ok=True)
                with fail_log.open("a", encoding="utf-8") as f:
                    f.write(
                        json.dumps(
                            {"id": loupan_id, "city": city, "url": url, "error": str(exc)},
                            ensure_ascii=False,
                        )
                        + "\n"
                    )

            if i % 20 == 0 or loupan_id in done:
                write_city_files(args.output_dir, by_city)
                save_checkpoint(checkpoint, done)

            print(f"[{i}/{total}] {city} {loupan_id} done={len(done)}", flush=True)
            time.sleep(args.delay)
    finally:
        if fetcher:
            fetcher.__exit__(None, None, None)

    write_city_files(args.output_dir, by_city)
    save_checkpoint(checkpoint, done)
    meta = {
        "total_input": total,
        "fetched_ok": len(done),
        "cities": {c: len(v) for c, v in sorted(by_city.items())},
        "output_dir": str(args.output_dir),
    }
    (args.output_dir / "_meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(meta, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()