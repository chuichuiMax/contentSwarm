"""Scrape Fang.com new-house list pages (/house/s/) for one city into JSON lines.

Example record:
{"city": "张家界", "id": "2717112760", "name": "崇文云境", "url": "...", ...}

Zhangjiajie: https://zhangjiajie.newhouse.fang.com/house/s/
Changsha:    https://cs.newhouse.fang.com/house/s/
"""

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

USER_AGENT = "Mozilla/5.0"

CITY_PRESETS: dict[str, tuple[str, str]] = {
    "张家界": ("zhangjiajie", "张家界"),
    "长沙": ("cs", "长沙"),
}

# 湖南省内房天下 newhouse 子域（与 hunan-loupan.json 中 city 字段一致）
HUNAN_CITY_SLUGS: dict[str, str] = {
    "长沙": "cs",
    "岳阳": "yueyang",
    "常德": "changde",
    "张家界": "zhangjiajie",
    "怀化": "huaihua",
    "株洲": "zhuzhou",
    "永州": "yongzhou",
    "湘潭": "xt",
    "湘西": "xiangxi",
    "益阳": "yiyang",
    "耒阳": "leiyang",
    "衡阳": "hengyang",
    "邵阳": "shaoyang",
    "郴州": "chenzhou",
    "娄底": "loudi",
}


def fetch_html(url: str, *, timeout: float = 25.0) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
    for enc in ("utf-8", "gb18030", "gbk"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _collapse(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip())


def parse_phone(block) -> str:
    tel = block.select_one(".tel p") if block else None
    if not tel:
        return ""
    text = tel.get_text(" ", strip=True)
    text = re.sub(r"\s+", " ", text).replace(" 转 ", " 转 ").strip()
    text = re.sub(r"(转\s+)+", "转 ", text)
    return text


def parse_layout(block) -> str:
    ht = block.select_one(".house_type")
    if not ht:
        return ""
    chunks: list[str] = []
    for child in ht.children:
        if getattr(child, "name", None) == "a":
            label = _collapse(child.get_text())
            if not label:
                continue
            if chunks and not chunks[-1].endswith("/"):
                chunks.append(" / ")
            chunks.append(label)
        elif isinstance(child, str):
            text = _collapse(child)
            if text in ("/", ""):
                continue
            if text == "/":
                chunks.append(" / ")
            else:
                chunks.append(text)
    raw = _collapse("".join(chunks)) if chunks else _collapse(ht.get_text(" ", strip=True))
    raw = re.sub(r"\s*/\s*", " / ", raw)
    raw = raw.replace(" / —", " —").replace(" /—", " —")
    return raw


def parse_price(block) -> str:
    root = block.select_one(".price_fix") or block
    unit = root.select_one(".nhouse_price")
    total = root.select_one(".zj_price")
    parts: list[str] = []
    if unit:
        num = unit.select_one("span")
        em = unit.select_one("em")
        if num and em:
            parts.append(f"{_collapse(num.get_text())}{_collapse(em.get_text())}")
        else:
            parts.append(_collapse(unit.get_text(" ", strip=True)))
    if total:
        parts.append(_collapse(total.get_text(" ", strip=True)))
    return "".join(parts)


def parse_tags(block) -> str:
    fy = block.select_one(".fangyuan")
    if not fy:
        return ""
    tags: list[str] = []
    for span in fy.select("span"):
        text = _collapse(span.get_text())
        if text:
            tags.append(text)
    for a in fy.select("a"):
        text = _collapse(a.get_text())
        if text and text not in tags:
            tags.append(text)
    return " ".join(tags)


def parse_promo(li) -> str:
    for sel in (".icon_hs", ".tehui", ".yh", ".youhui", ".cuxiao"):
        el = li.select_one(sel)
        if el:
            text = _collapse(el.get_text(" ", strip=True))
            if text:
                return text
    title = li.select_one(".nlc_img img[alt]")
    if title:
        pass
    for img in li.select(".nlc_img img[title]"):
        text = _collapse(img.get("title") or "")
        if text and "优惠" in text:
            return text
    return ""


def parse_list_item(li, *, city: str, site_root: str) -> dict[str, str] | None:
    loupan_id = ""
    raw_id = li.get("id") or ""
    match = re.search(r"(\d+)", raw_id)
    if match:
        loupan_id = match.group(1)
    link = li.select_one(".nlcd_name a[href*='loupan']")
    if link is None:
        link = li.select_one("a[href*='loupan']")
    if link is None:
        return None
    href = (link.get("href") or "").strip()
    url = urljoin(site_root, href)
    if not loupan_id:
        m = re.search(r"/loupan/(\d+)\.htm", url)
        loupan_id = m.group(1) if m else ""
    if not loupan_id:
        return None
    name = _collapse(link.get_text())
    details = li.select_one(".nlc_details") or li
    address_el = details.select_one(".address a")
    address = _collapse(address_el.get_text(" ", strip=True)) if address_el else ""
    return {
        "city": city,
        "id": loupan_id,
        "name": name,
        "url": url,
        "layout": parse_layout(details),
        "address": address,
        "phone": parse_phone(details),
        "tags": parse_tags(details),
        "price": parse_price(details),
        "promo": parse_promo(li),
    }


def next_page_url(html: str, current_url: str) -> str | None:
    soup = BeautifulSoup(html, "html.parser")
    root = urlparse(current_url)
    site_root = f"{root.scheme}://{root.netloc}"
    for a in soup.select("div.page_box a, .page a, .page-box a"):
        if _collapse(a.get_text()) != "下一页":
            continue
        href = a.get("href")
        if not href:
            return None
        return urljoin(site_root, href)
    return None


def scrape_city_list(
    *,
    city_slug: str,
    city_name: str,
    delay_sec: float,
) -> list[dict[str, str]]:
    site_root = f"https://{city_slug}.newhouse.fang.com"
    page_url = f"{site_root}/house/s/"

    records: list[dict[str, str]] = []
    seen_ids: set[str] = set()
    visited_pages: set[str] = set()

    while page_url and page_url not in visited_pages:
        visited_pages.add(page_url)
        time.sleep(0 if not records else delay_sec)
        try:
            page_html = fetch_html(page_url)
        except urllib.error.URLError as exc:
            print(f"stop: {page_url}: {exc}", flush=True)
            break
        soup = BeautifulSoup(page_html, "html.parser")
        items = soup.select("li[id^=lp_]")
        for li in items:
            row = parse_list_item(li, city=city_name, site_root=site_root)
            if row is None or row["id"] in seen_ids:
                continue
            seen_ids.add(row["id"])
            records.append(row)
        print(f"{page_url} -> {len(items)} cards, total unique {len(records)}", flush=True)
        nxt = next_page_url(page_html, page_url)
        if not nxt or nxt == page_url:
            break
        page_url = nxt
    return records


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--city", default="张家界", help="Display city name in JSON (default 张家界)")
    parser.add_argument(
        "--slug",
        default="",
        help="Fang subdomain, e.g. zhangjiajie or cs (default from --city preset)",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=Path(r"C:\Users\10533\Desktop\楼盘\fang_张家界_loupan_list.jsonl"),
    )
    parser.add_argument("--json-array", action="store_true", help="Write a JSON array instead of JSONL")
    parser.add_argument("--delay", type=float, default=0.8, help="Seconds between page requests")
    args = parser.parse_args()

    preset = CITY_PRESETS.get(args.city)
    city_slug = args.slug or (preset[0] if preset else args.city)
    city_name = preset[1] if preset and not args.slug else args.city

    rows = scrape_city_list(city_slug=city_slug, city_name=city_name, delay_sec=args.delay)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    if args.json_array:
        args.output.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    else:
        with args.output.open("w", encoding="utf-8") as fh:
            for row in rows:
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(f"wrote {len(rows)} records -> {args.output}", flush=True)


if __name__ == "__main__":
    main()