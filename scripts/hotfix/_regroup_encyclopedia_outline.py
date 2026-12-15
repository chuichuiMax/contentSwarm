#!/usr/bin/env python3
"""把已识别的百科条目归到品牌下：品牌是第二级，品名是第三级。"""
from __future__ import annotations

import asyncio
import json
import os
import re

ADVANTAGE = "品牌产品优势"
PART1 = [
    (
        "瑞士西卡",
        [
            "加固剂",
            "抗裂粉刷石膏",
            "防碱面层腻子",
            "耐水面层腻子",
            "轻质石膏",
            "嵌缝石膏",
            "智恒墙锢",
            "粉刷石膏",
            "嵌缝石膏（芜湖）",
            "智恒衬ZH01-7",
        ],
        "瑞士西卡智恒",
    ),
    ("荷兰阿克苏诺贝尔", ["墙漆（广州）"], "荷兰阿克苏诺贝尔"),
    ("多乐士", ["墙漆（中国）"], "多乐士"),
]
PREFIXES = [
    ("水电", [("舒芯", "舒芯"), ("优畅", "优畅"), ("电工", "电工"), ("金杯", "金杯"), ("秋叶原", "秋叶原"), ("森林回响", "森林回响"), ("PD德优", "德优"), ("德优", "德优")]),
    ("木工", [("可耐福", "可耐福"), ("巴西LP", "巴西LP"), ("巴西", "巴西LP")]),
    ("镶贴", [("海螺", "海螺"), ("中联新材", "中联新材"), ("中联", "中联新材"), ("固特邦", "固特邦")]),
]


def split_advantage(content: str) -> tuple[str, str]:
    text = str(content or "")
    index = text.find(ADVANTAGE)
    if index < 0:
        return text.strip(), ""
    body = text[:index].rstrip(" 。\n")
    rest = text[index + len(ADVANTAGE) :].lstrip("：: \n")
    return body.strip(), rest.strip()


def brand_blurbs(text: str) -> dict[str, str]:
    found: dict[str, str] = {}
    pieces = re.split(r"(?<=。)(?=[^。：]{2,30}：)", str(text or "").strip())
    for piece in pieces:
        name, separator, blurb = piece.partition("：")
        if separator and name.strip() and blurb.strip():
            found[name.strip()] = blurb.strip()
    return found


def _named_groups(items: list[dict], catalog: dict[str, str]) -> list[dict]:
    by_title = {str(item.get("title") or ""): item for item in items}
    used: set[str] = set()
    groups = []
    for display, titles, catalog_key in PART1:
        chosen = []
        advantages = [catalog[catalog_key]] if catalog.get(catalog_key) else []
        for name in titles:
            item = by_title.get(name)
            if item is None:
                continue
            used.add(name)
            body, advantage = split_advantage(item.get("content") or "")
            if advantage:
                advantages.append(advantage)
            chosen.append({"title": name, "content": body})
        if chosen:
            groups.append({"title": display, "content": advantages[0] if advantages else "", "items": chosen})
    for item in items:
        name = str(item.get("title") or "")
        if name in used:
            continue
        body, advantage = split_advantage(item.get("content") or "")
        groups.append({"title": name, "content": advantage, "items": [{"title": name, "content": body}]})
    return groups


def _prefix_groups(items: list[dict], part_title: str) -> list[dict]:
    rules = []
    for key, pairs in PREFIXES:
        if key in part_title:
            rules = pairs
            break
    buckets: list[dict] = []
    index: dict[str, dict] = {}
    for item in items:
        name = str(item.get("title") or "")
        brand = next((display for prefix, display in rules if name.startswith(prefix)), name)
        body, advantage = split_advantage(item.get("content") or "")
        group = index.get(brand)
        if group is None:
            group = {"title": brand, "content": advantage, "items": []}
            index[brand] = group
            buckets.append(group)
        elif advantage and not group["content"]:
            group["content"] = advantage
        group["items"].append({"title": name, "content": body})
    return buckets


def regroup_outline(outline: dict) -> dict:
    parts = []
    for part in outline.get("parts") or []:
        if part.get("groups"):
            parts.append(part)
            continue
        catalog: dict[str, str] = {}
        products = []
        for item in part.get("items") or []:
            title = str(item.get("title") or "")
            if title.startswith(ADVANTAGE):
                catalog.update(brand_blurbs(item.get("content") or ""))
                continue
            products.append(item)
        title = str(part.get("title") or "")
        groups = _named_groups(products, catalog) if "涂裱" in title else _prefix_groups(products, title)
        parts.append({"title": title, "groups": groups})
    return {"title": outline.get("title") or "", "parts": parts}


def _check() -> None:
    blurbs = brand_blurbs(
        "瑞士西卡智恒：1、全球建材跨国巨头，百年品牌；2、法国A+认证；3、超强抗开裂。"
        "荷兰阿克苏诺贝尔：1、源于英国。多乐士：1、诗珑源自于德国。"
    )
    assert blurbs["瑞士西卡智恒"].startswith("1、全球建材")
    assert "荷兰" not in blurbs["瑞士西卡智恒"]
    assert blurbs["多乐士"].startswith("1、诗珑")
    outline = regroup_outline(
        {
            "title": "材料",
            "parts": [
                {
                    "title": "第1部分:涂裱工材料",
                    "items": [
                        {"title": "加固剂", "content": "界面增强"},
                        {"title": "墙漆（广州）", "content": "耐擦洗"},
                        {"title": "品牌产品优势（涂裱工材料）", "content": "瑞士西卡智恒：百年品牌。荷兰阿克苏诺贝尔：无添加。"},
                    ],
                }
            ],
        }
    )
    first = outline["parts"][0]["groups"][0]
    assert first["title"] == "瑞士西卡"
    assert first["items"][0]["title"] == "加固剂"
    assert first["content"] == "百年品牌。"
    print("CHECK_OK")


async def _update() -> None:
    import asyncpg

    url = (os.environ.get("POSTGRES_URL") or "").replace("postgresql+asyncpg://", "postgresql://")
    conn = await asyncpg.connect(url)
    rows = await conn.fetch("select id, outline from encyclopedia_files order by created_at")
    for row in rows:
        outline = row["outline"]
        if isinstance(outline, str):
            outline = json.loads(outline)
        updated = regroup_outline(outline)
        await conn.execute(
            "update encyclopedia_files set outline = $1::json where id = $2",
            json.dumps(updated, ensure_ascii=False),
            row["id"],
        )
        for part in updated["parts"]:
            print(part["title"])
            for group in part["groups"]:
                names = "、".join(item["title"] for item in group["items"])
                print(f"  {group['title']} | {names}")
    await conn.close()


if __name__ == "__main__":
    if os.environ.get("CHECK") == "1":
        _check()
    else:
        asyncio.run(_update())
