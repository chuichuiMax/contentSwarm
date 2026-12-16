"""Download Fang.com loupan floor-plan images (户型 list_900) into per-id folders."""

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
USER_AGENT = "Mozilla/5.0"
CAPTCHA_MARKERS = ("checkyzm", "slider", "验证码")
HUXING_HREF_MARKERS = ("list_900", "d_house_", "/photo/d_")
# house: imgwcs2.* ; newer 实景 often: loupanwl.* / oaapp-ios|oaapp-android
VIEWIMAGE_URL_RE = re.compile(
    r"(?:https?:)?//[a-z0-9]+\.soufunimg\.com/viewimage/[^\s\"'<>]+",
    re.I,
)
VIEWIMAGE_GUID_RE = re.compile(
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.I
)
VIEWIMAGE_SIZE_RE = re.compile(r"/(\d+)x(\d+)\.(jpg|jpeg|png|webp|gif)$", re.I)


def viewimage_asset_key(url: str) -> str:
    if not url:
        return ""
    base = url.split("?")[0]
    guid = VIEWIMAGE_GUID_RE.search(base)
    if guid:
        return guid.group(0).lower()
    return VIEWIMAGE_SIZE_RE.sub("", base)


def viewimage_pixel_area(url: str) -> int:
    base = (url or "").split("?")[0]
    m = VIEWIMAGE_SIZE_RE.search(base)
    if not m:
        return 0
    return int(m.group(1)) * int(m.group(2))


def build_viewimage_best_map(html: str) -> dict[str, str]:
    """From Fang album/detail HTML, map each viewimage asset to its largest URL."""
    best: dict[str, tuple[int, str]] = {}
    for raw in VIEWIMAGE_URL_RE.findall(html):
        full = raw if raw.startswith("http") else "https:" + raw
        clean = full.split("?")[0]
        key = viewimage_asset_key(clean)
        if not key:
            continue
        area = viewimage_pixel_area(clean)
        prev = best.get(key)
        if prev is None or area > prev[0]:
            best[key] = (area, clean)
    return {k: v[1] for k, v in best.items()}


def best_viewimage_url(url: str, html_map: dict[str, str]) -> str:
    if not url:
        return ""
    key = viewimage_asset_key(url)
    if key and key in html_map:
        return html_map[key]
    return normalize_image_url(url, url, strip_size_suffix=True)


def list_900_url(list_url: str, loupan_id: str) -> str:
    base = list_url.split("/loupan/")[0]
    return f"{base}/loupan/{loupan_id}{LIST_900_SUFFIX}"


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


def parse_huxing_list(html: str, page_url: str) -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")
    items: list[dict] = []
    seen: set[str] = set()

    for a in soup.find_all("a", href=True):
        href = a["href"]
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


def parse_detail_large_image(html: str, page_url: str, *, hint_url: str = "") -> str:
    if hint_url:
        mapped = best_viewimage_url(hint_url, build_viewimage_best_map(html))
        if viewimage_pixel_area(mapped) > viewimage_pixel_area(hint_url):
            return mapped
    soup = BeautifulSoup(html, "html.parser")
    for sel in ("#sfbd_banner img", ".bigimg img", ".showimg img", ".imgscroll img"):
        img = soup.select_one(sel)
        if not img:
            continue
        src = normalize_image_url(
            img.get("src") or img.get("data-src") or "", page_url, strip_size_suffix=True
        )
        if src and "viewimage" in src and "logo" not in src.lower():
            return src
    for img in soup.find_all("img"):
        src = normalize_image_url(
            img.get("src") or img.get("data-src") or "", page_url, strip_size_suffix=True
        )
        if not src or "viewimage" not in src or "navigation" in src:
            continue
        if viewimage_pixel_area(src) >= 200_000:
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
        try:
            if self._context and self._owns_context:
                self._context.close()
        except Exception:  # noqa: BLE001
            pass
        try:
            if self._playwright:
                self._playwright.stop()
        except Exception:  # noqa: BLE001
            pass

    @staticmethod
    def is_browser_dead_error(exc: BaseException) -> bool:
        msg = str(exc).lower()
        needles = (
            "target page",
            "target closed",
            "browser has been closed",
            "connection closed",
            "cdp session",
            "protocol error",
            "session closed",
        )
        return any(n in msg for n in needles)

    def reconnect_cdp(self) -> None:
        if not self.cdp_url:
            return
        assert self._playwright is not None
        browser = self._playwright.chromium.connect_over_cdp(self.cdp_url)
        self._context = browser.contexts[0] if browser.contexts else browser.new_context()
        self._page = self._context.pages[0] if self._context.pages else self._context.new_page()

    def _page_html(self) -> str:
        assert self._page is not None
        last_err: Exception | None = None
        for _ in range(40):
            try:
                return self._page.content()
            except Exception as exc:  # noqa: BLE001
                msg = str(exc).lower()
                if "navigating" in msg or "context was destroyed" in msg:
                    last_err = exc
                    time.sleep(0.35)
                    continue
                raise
        if last_err:
            raise last_err
        raise RuntimeError("failed to read page html")

    def _get_html_once(self, url: str) -> str:
        assert self._page is not None
        if not self.cdp_url and not getattr(self, "_warmed", False):
            self._page.goto("https://www.fang.com/", wait_until="domcontentloaded", timeout=120_000)
            time.sleep(2)
            self._warmed = True
        self._page.goto(url, wait_until="domcontentloaded", timeout=120_000)
        try:
            self._page.wait_for_load_state("networkidle", timeout=20_000)
        except Exception:
            pass
        deadline = time.time() + self.captcha_wait_sec
        warned = False
        while time.time() < deadline:
            html = self._page_html()
            if not is_captcha_html(html):
                return html
            if not warned:
                print("房天下验证码拦截：请在浏览器中完成验证，脚本会自动继续…", flush=True)
                warned = True
            time.sleep(1.5)
        html = self._page_html()
        if is_captcha_html(html):
            raise RuntimeError(f"captcha not cleared for {url}")
        return html

    def get_html(self, url: str) -> str:
        last_err: Exception | None = None
        for attempt in range(5):
            try:
                return self._get_html_once(url)
            except Exception as exc:  # noqa: BLE001
                last_err = exc
                if self.cdp_url and self.is_browser_dead_error(exc) and attempt < 4:
                    print(f"浏览器 CDP 断开，正在重连 ({attempt + 1}/4)…", flush=True)
                    time.sleep(2.0)
                    try:
                        self.reconnect_cdp()
                    except Exception as re_exc:  # noqa: BLE001
                        last_err = re_exc
                    continue
                raise
        if last_err:
            raise last_err
        raise RuntimeError(f"failed to fetch {url}")


LOUPAN_LIST_PATH = Path(r"C:\Users\10533\Desktop\楼盘\hunan-loupan.json")


def load_deleted_loupan_ids(path: Path) -> set[str]:
    """Ids flagged deleted in the loupan list are not queried again."""
    if not path.is_file():
        return set()
    data = json.loads(path.read_text(encoding="utf-8"))
    rows = data if isinstance(data, list) else data.get("items") or []
    return {str(row.get("id") or "") for row in rows if row.get("deleted") and row.get("id")}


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

        page_url = list_900_url(list_url, loupan_id)
        out_dir = output_dir / loupan_id
        try:
            html = browser.get_html(page_url)
            items = parse_huxing_list(html, page_url)
            manifest: list[dict] = []
            if not items:
                out_dir.mkdir(parents=True, exist_ok=True)
                (out_dir / "_manifest.json").write_text(
                    json.dumps(
                        {
                            "id": loupan_id,
                            "city": city,
                            "list_url": list_url,
                            "list_900_url": page_url,
                            "楼盘名称": row.get("楼盘名称", ""),
                            "items": [],
                            "note": "no floor-plan images on list_900 page",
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
                        "list_900_url": page_url,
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
    parser = argparse.ArgumentParser(description="Download Fang list_900 floor-plan images by loupan id.")
    parser.add_argument(
        "--input",
        type=Path,
        default=Path(r"C:\Users\10533\Desktop\楼盘\housedetail_by_city\张家界.json"),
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
    parser.add_argument("--city", default="张家界")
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