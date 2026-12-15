"""Download Fang.com loupan floor-plan images from the photo gallery (/photo/)."""

from __future__ import annotations

import argparse
import json
import re
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

LIST_900_SUFFIX = "/photo/list_900.htm"
PHOTO_HUB_SUFFIX = "/photo/"
USER_AGENT = "Mozilla/5.0"
CAPTCHA_MARKERS = ("checkyzm", "slider", "验证码")
HUXING_DATA_TYPE = "900"
HUXING_HREF_MARKERS = ("list_900", "d_house_", "/photo/d_")
VIDEO_HREF_MARKERS = ("list_999", "/photo/video", "楼盘视频", "photo/list_sp")


def loupan_site_base(list_url: str) -> str:
    return list_url.split("/loupan/")[0]


def photo_hub_url(list_url: str, loupan_id: str) -> str:
    return f"{loupan_site_base(list_url)}/loupan/{loupan_id}{PHOTO_HUB_SUFFIX}"


def list_900_url(list_url: str, loupan_id: str) -> str:
    return f"{loupan_site_base(list_url)}/loupan/{loupan_id}{LIST_900_SUFFIX}"


def is_video_href(href: str) -> bool:
    h = href.lower()
    return any(m.lower() in h for m in VIDEO_HREF_MARKERS)


def is_captcha_html(html: str) -> bool:
    snippet = html[:4000].lower()
    return any(m.lower() in snippet for m in CAPTCHA_MARKERS) or len(html) < 5000


def normalize_image_url(src: str, page_url: str, *, strip_size_suffix: bool = False) -> str:
    if not src:
        return ""
    src = src.strip()
    if src.startswith("//"):
        src = "https:" + src
    elif src.startswith("/"):
        parsed = urlparse(page_url)
        src = f"{parsed.scheme}://{parsed.netloc}{src}"
    elif not src.startswith("http"):
        src = urljoin(page_url, src)
    if strip_size_suffix:
        src = re.sub(r"(_\d{2,4}x\d{2,4})(?=\.\w+$)", "", src)
        src = re.sub(r"/(\d{2,4}x\d{2,4})(?=\.\w+(?:\?|$))", "", src)
        src = src.replace("/small/", "/big/").replace("/thumb/", "/")
    return src.split("?")[0]


def parse_photo_hub_huxing(html: str, page_url: str) -> list[dict]:
    """户型相册：photo 总页里 data-type=900 且 data-kind=image（不含楼盘视频）。"""
    soup = BeautifulSoup(html, "html.parser")
    items: list[dict] = []
    seen: set[str] = set()

    for node in soup.select(f'[data-type="{HUXING_DATA_TYPE}"][data-kind="image"]'):
        img = node.find("img")
        if not img:
            continue
        src_raw = img.get("src") or img.get("data-src") or ""
        if "fang_logo" in src_raw or "qrcode" in src_raw:
            continue
        picid = str(node.get("picid") or "").strip()
        title = (img.get("alt") or node.get("title") or "").strip() or (
            f"huxing_{picid}" if picid else "huxing"
        )
        src = normalize_image_url(src_raw, page_url, strip_size_suffix=True)
        key = picid or src
        if not src or key in seen:
            continue
        seen.add(key)
        items.append(
            {
                "title": title,
                "detail_url": page_url,
                "image_url": src,
                "picid": picid,
            }
        )
    return items


def parse_huxing_list(html: str, page_url: str) -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")
    items: list[dict] = []
    seen: set[str] = set()

    for a in soup.find_all("a", href=True):
        href = a["href"]
        if is_video_href(href):
            continue
        if not any(m in href for m in HUXING_HREF_MARKERS):
            continue
        img = a.find("img")
        if not img:
            continue
        src_raw = img.get("src") or img.get("data-src") or ""
        if "fang_logo" in src_raw or "qrcode" in src_raw:
            continue
        full_href = urljoin(page_url, href)
        src = normalize_image_url(src_raw, page_url, strip_size_suffix=False)
        alt = (img.get("alt") or a.get_text(" ", strip=True) or "huxing").strip()
        key = full_href if any(x in full_href for x in ("list_900_", "d_house_")) else src
        if not src or key in seen:
            continue
        seen.add(key)
        items.append(
            {
                "title": alt,
                "detail_url": full_href,
                "image_url": src,
            }
        )
    return items


def parse_detail_large_image(html: str, page_url: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    for sel in ("#sfbd_banner img", ".bigimg img", ".showimg img", ".imgscroll img", "img"):
        img = soup.select_one(sel)
        if not img:
            continue
        src = normalize_image_url(
            img.get("src") or img.get("data-src") or "", page_url, strip_size_suffix=True
        )
        if src and "soufunimg" in src and "logo" not in src.lower():
            return src
    return ""


def fetch_bytes(url: str, timeout: float = 60.0) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Referer": "https://www.fang.com/"})
    return urllib.request.urlopen(req, timeout=timeout).read()


def save_image(url: str, dest: Path, *, fallback_url: str = "") -> str:
    """Save image bytes; return the URL that succeeded."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    last_err: Exception | None = None
    for candidate in (url, fallback_url):
        if not candidate:
            continue
        try:
            dest.write_bytes(fetch_bytes(candidate))
            return candidate
        except urllib.error.HTTPError as exc:
            last_err = exc
    if last_err:
        raise last_err
    raise RuntimeError("no image url to download")


def safe_filename(text: str, fallback: str) -> str:
    text = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", text).strip(" .")
    return text[:80] if text else fallback


def guess_ext(url: str) -> str:
    path = urlparse(url).path.lower()
    for ext in (".jpg", ".jpeg", ".png", ".webp", ".gif"):
        if path.endswith(ext):
            return ext
    return ".jpg"


class BrowserFetcher:
    def __init__(
        self,
        *,
        profile_dir: Path,
        headed: bool,
        captcha_wait_sec: float,
        cdp_url: str = "",
    ) -> None:
        self.profile_dir = profile_dir
        self.headed = headed
        self.captcha_wait_sec = captcha_wait_sec
        self.cdp_url = cdp_url.strip()
        self._playwright = None
        self._context = None
        self._page = None
        self._owns_context = False

    def __enter__(self) -> BrowserFetcher:
        from playwright.sync_api import sync_playwright

        self._playwright = sync_playwright().start()
        if self.cdp_url:
            browser = self._playwright.chromium.connect_over_cdp(self.cdp_url)
            self._context = browser.contexts[0]
            self._page = self._context.pages[0] if self._context.pages else self._context.new_page()
            self._owns_context = False
            return self

        self.profile_dir.mkdir(parents=True, exist_ok=True)
        launch_kwargs: dict = {
            "user_data_dir": str(self.profile_dir),
            "headless": not self.headed,
            "locale": "zh-CN",
        }
        try:
            self._context = self._playwright.chromium.launch_persistent_context(
                channel="chrome",
                **launch_kwargs,
            )
        except Exception:
            self._context = self._playwright.chromium.launch_persistent_context(**launch_kwargs)
        self._page = self._context.pages[0] if self._context.pages else self._context.new_page()
        self._owns_context = True
        return self

    def __exit__(self, *args) -> None:
        if self._context and self._owns_context:
            self._context.close()
        if self._playwright:
            self._playwright.stop()

    def get_html(self, url: str) -> str:
        assert self._page is not None
        if not self.cdp_url and not getattr(self, "_warmed", False):
            self._page.goto("https://www.fang.com/", wait_until="domcontentloaded", timeout=120_000)
            time.sleep(2)
            self._warmed = True
        self._page.goto(url, wait_until="domcontentloaded", timeout=120_000)
        deadline = time.time() + self.captcha_wait_sec
        warned = False
        while time.time() < deadline:
            html = self._page.content()
            if not is_captcha_html(html):
                return html
            if not warned:
                print("房天下验证码拦截：请在浏览器中完成验证，脚本会自动继续…", flush=True)
                warned = True
            time.sleep(1.5)
        html = self._page.content()
        if is_captcha_html(html):
            raise RuntimeError(f"captcha not cleared for {url}")
        return html


LOUPAN_LIST_PATH = Path(r"C:\Users\10533\Desktop\楼盘\hunan-loupan.json")


def load_deleted_loupan_ids(path: Path) -> set[str]:
    """Ids flagged deleted in the loupan list are not queried again."""
    if not path.is_file():
        return set()
    data = json.loads(path.read_text(encoding="utf-8"))
    rows = data if isinstance(data, list) else data.get("items") or []
    return {str(row.get("id") or "") for row in rows if row.get("deleted") and row.get("id")}


def load_loupan_rows(
    path: Path,
    *,
    city: str = "",
    deleted_ids: set[str] | None = None,
) -> list[dict]:
    """Rows from hunan-loupan.json: skip deleted, require id + loupan home url."""
    if not path.is_file():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    rows = data if isinstance(data, list) else data.get("items") or []
    out: list[dict] = []
    for row in rows:
        if row.get("deleted"):
            continue
        loupan_id = str(row.get("id") or "")
        if not loupan_id or (deleted_ids and loupan_id in deleted_ids):
            continue
        row_city = str(row.get("city") or "")
        if city and row_city != city:
            continue
        list_url = str(row.get("url") or "")
        if not list_url:
            continue
        out.append(
            {
                "id": loupan_id,
                "city": row_city,
                "list_url": list_url,
                "楼盘名称": str(row.get("name") or ""),
            }
        )
    return out


def load_items(input_path: Path, city: str) -> list[dict]:
    data = json.loads(input_path.read_text(encoding="utf-8"))
    if isinstance(data, list):
        rows = data
    else:
        rows = data.get("items") or []
    out = [r for r in rows if (r.get("city") or "") == city]
    if out:
        return out
    return rows


def city_json_files(input_dir: Path, *, skip: set[str]) -> list[Path]:
    files = sorted(
        p
        for p in input_dir.glob("*.json")
        if not p.name.startswith("_") and p.stem not in skip
    )
    return files


def run_city_batch(
    browser: BrowserFetcher,
    *,
    city: str,
    rows: list[dict],
    output_dir: Path,
    input_label: str,
    delay: float,
    fetch_detail: bool,
    continue_on_captcha: bool,
    checkpoint: Path | None = None,
    deleted_ids: set[str] | None = None,
) -> tuple[dict, bool]:
    """Returns (stats, stop_all). ``stop_all`` is True when captcha aborted the batch."""
    output_dir.mkdir(parents=True, exist_ok=True)
    checkpoint = checkpoint or (output_dir / "_checkpoint_done_ids.json")
    done: set[str] = set()
    if checkpoint.is_file():
        done = set(json.loads(checkpoint.read_text(encoding="utf-8")))

    fail_log = output_dir / "_failures.jsonl"
    stats = {"ok": 0, "skipped": 0, "failed": 0, "images": 0, "city": city}
    stop_all = False

    for idx, row in enumerate(rows, start=1):
        loupan_id = str(row["id"])
        if deleted_ids and loupan_id in deleted_ids:
            stats["skipped"] += 1
            continue
        if loupan_id in done:
            stats["skipped"] += 1
            continue
        list_url = row.get("list_url") or ""
        if not list_url:
            print(f"skip {loupan_id}: missing list_url", flush=True)
            stats["failed"] += 1
            continue

        page_url = photo_hub_url(list_url, loupan_id)
        out_dir = output_dir / loupan_id
        try:
            html = browser.get_html(page_url)
            items = parse_photo_hub_huxing(html, page_url)
            list_900_page = ""
            if not items:
                list_900_page = list_900_url(list_url, loupan_id)
                html = browser.get_html(list_900_page)
                items = parse_huxing_list(html, list_900_page)
            manifest: list[dict] = []
            if not items:
                out_dir.mkdir(parents=True, exist_ok=True)
                (out_dir / "_manifest.json").write_text(
                    json.dumps(
                        {
                            "id": loupan_id,
                            "city": city,
                            "list_url": list_url,
                            "photo_hub_url": page_url,
                            "list_900_url": list_900_page,
                            "楼盘名称": row.get("楼盘名称", ""),
                            "items": [],
                            "note": "no floor-plan images on photo hub",
                        },
                        ensure_ascii=False,
                        indent=2,
                    ),
                    encoding="utf-8",
                )
                done.add(loupan_id)
                stats["ok"] += 1
                continue
            for i, item in enumerate(items, start=1):
                thumb_url = item["image_url"]
                img_url = thumb_url
                if fetch_detail and any(
                    x in item["detail_url"] for x in ("list_900_", "d_house_")
                ):
                    try:
                        detail_html = browser.get_html(item["detail_url"])
                        large = parse_detail_large_image(detail_html, item["detail_url"])
                        if large:
                            img_url = large
                    except Exception:
                        pass
                name = safe_filename(item["title"], f"huxing_{i}")
                ext = guess_ext(img_url)
                filename = f"{i:02d}_{name}{ext}"
                saved_url = save_image(img_url, out_dir / filename, fallback_url=thumb_url)
                img_url = saved_url
                manifest.append(
                    {
                        "title": item["title"],
                        "detail_url": item["detail_url"],
                        "image_url": img_url,
                        "file": filename,
                    }
                )
                stats["images"] += 1

            (out_dir / "_manifest.json").write_text(
                json.dumps(
                    {
                        "id": loupan_id,
                        "city": city,
                        "list_url": list_url,
                        "photo_hub_url": page_url,
                        "list_900_url": list_900_page,
                        "楼盘名称": row.get("楼盘名称", ""),
                        "items": manifest,
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
            done.add(loupan_id)
            stats["ok"] += 1
        except Exception as exc:  # noqa: BLE001
            stats["failed"] += 1
            with fail_log.open("a", encoding="utf-8") as f:
                f.write(
                    json.dumps(
                        {"id": loupan_id, "url": page_url, "error": str(exc)},
                        ensure_ascii=False,
                    )
                    + "\n"
                )
            if not continue_on_captcha and "captcha" in str(exc).lower():
                print(f"验证码未通过，已停止：{page_url}", flush=True)
                stop_all = True
                break

        checkpoint.write_text(json.dumps(sorted(done), ensure_ascii=False), encoding="utf-8")
        print(
            f"[{city}] [{idx}/{len(rows)}] {loupan_id} ok={stats['ok']} "
            f"imgs={stats['images']} fail={stats['failed']}",
            flush=True,
        )
        time.sleep(delay)

    meta = {
        "city": city,
        "input": input_label,
        "output_dir": str(output_dir),
        "total": len(rows),
        **{k: stats[k] for k in ("ok", "skipped", "failed", "images")},
        "done_ids": len(done),
    }
    (output_dir / "_meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(meta, ensure_ascii=False, indent=2), flush=True)
    return stats, stop_all


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Download Fang photo-hub floor-plan images (户型) by loupan id."
    )
    parser.add_argument(
        "--input",
        type=Path,
        default=Path(r"C:\Users\10533\Desktop\楼盘\housedetail_by_city\张家界.json"),
        help="Per-city housedetail JSON (use with --from-housedetail).",
    )
    parser.add_argument(
        "--from-housedetail",
        action="store_true",
        help="Iterate --input / --input-dir instead of --loupan-list.",
    )
    parser.add_argument(
        "--input-dir",
        type=Path,
        default=Path(r"C:\Users\10533\Desktop\楼盘\housedetail_by_city"),
        help="Directory of per-city JSON from housedetail scrape (use with --all-cities).",
    )
    parser.add_argument(
        "--all-cities",
        action="store_true",
        help="Download all cities in --input-dir (per-city checkpoint under --output-root).",
    )
    parser.add_argument(
        "--skip-cities",
        default="张家界",
        help="Comma-separated city names to skip when using --all-cities (default: 张家界).",
    )
    parser.add_argument(
        "--city",
        default="",
        help="Only this city (loupan-list mode). Empty = all cities in the list.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path(r"C:\Users\10533\Desktop\楼盘\huxing_images\张家界"),
    )
    parser.add_argument(
        "--output-root",
        type=Path,
        default=Path(r"C:\Users\10533\Desktop\楼盘\huxing_images"),
        help="Parent folder for per-city output when using --all-cities.",
    )
    parser.add_argument(
        "--profile-dir",
        type=Path,
        default=Path(r"C:\Users\10533\Desktop\楼盘\.fang_browser_profile"),
    )
    parser.add_argument("--headed", action="store_true", help="Show browser (helps pass captcha once).")
    parser.add_argument(
        "--cdp-url",
        default="",
        help="Connect to running Chrome (remote debugging), e.g. http://127.0.0.1:9222",
    )
    parser.add_argument("--captcha-wait-sec", type=float, default=120.0)
    parser.add_argument(
        "--continue-on-captcha",
        action="store_true",
        help="Keep going when captcha blocks a loupan (default: stop on first captcha failure).",
    )
    parser.add_argument("--delay", type=float, default=0.8)
    parser.add_argument("--fetch-detail", action="store_true", help="Open detail page for larger image.")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--checkpoint", type=Path, default=None)
    parser.add_argument(
        "--loupan-list",
        type=Path,
        default=LOUPAN_LIST_PATH,
        help="Source loupan list. Rows with deleted=true are skipped.",
    )
    args = parser.parse_args()
    deleted_ids = load_deleted_loupan_ids(args.loupan_list)
    if deleted_ids:
        print(f"跳过已删除楼盘 {len(deleted_ids)} 条", flush=True)

    skip_cities = {c.strip() for c in args.skip_cities.split(",") if c.strip()}

    with BrowserFetcher(
        profile_dir=args.profile_dir,
        headed=args.headed,
        captcha_wait_sec=args.captcha_wait_sec,
        cdp_url=args.cdp_url,
    ) as browser:
        if not args.from_housedetail and not args.all_cities:
            rows = load_loupan_rows(
                args.loupan_list, city=args.city, deleted_ids=deleted_ids
            )
            if args.limit:
                rows = rows[: args.limit]
            if not rows:
                print("无待下载楼盘（检查 --loupan-list / --city）", flush=True)
                return
            by_city: dict[str, list[dict]] = {}
            for row in rows:
                by_city.setdefault(row["city"] or "未知", []).append(row)
            for city_name, city_rows in sorted(by_city.items()):
                print(f"=== 城市: {city_name} ({len(city_rows)} 楼盘) ===", flush=True)
                stats, stop_all = run_city_batch(
                    browser,
                    city=city_name,
                    rows=city_rows,
                    output_dir=args.output_root / city_name,
                    input_label=str(args.loupan_list),
                    delay=args.delay,
                    fetch_detail=args.fetch_detail,
                    continue_on_captcha=args.continue_on_captcha,
                    checkpoint=args.checkpoint,
                    deleted_ids=deleted_ids,
                )
                if stop_all:
                    break
            return

        if args.all_cities:
            city_files = city_json_files(args.input_dir, skip=skip_cities)
            summary: list[dict] = []
            for city_path in city_files:
                city = city_path.stem
                rows = load_items(city_path, city)
                if args.limit:
                    rows = rows[: args.limit]
                print(f"=== 城市: {city} ({len(rows)} 楼盘) ===", flush=True)
                stats, stop_all = run_city_batch(
                    browser,
                    city=city,
                    rows=rows,
                    output_dir=args.output_root / city,
                    input_label=str(city_path),
                    delay=args.delay,
                    fetch_detail=args.fetch_detail,
                    continue_on_captcha=args.continue_on_captcha,
                    checkpoint=args.checkpoint,
                    deleted_ids=deleted_ids,
                )
                summary.append(stats)
                if stop_all:
                    break
            args.output_root.mkdir(parents=True, exist_ok=True)
            (args.output_root / "_all_cities_summary.json").write_text(
                json.dumps(summary, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            return

        rows = load_items(args.input, args.city)
        if args.limit:
            rows = rows[: args.limit]
        run_city_batch(
            browser,
            city=args.city,
            rows=rows,
            output_dir=args.output_dir,
            input_label=str(args.input),
            delay=args.delay,
            fetch_detail=args.fetch_detail,
            continue_on_captcha=args.continue_on_captcha,
            checkpoint=args.checkpoint,
            deleted_ids=deleted_ids,
        )


if __name__ == "__main__":
    main()