"""Proxy Hi-Run official designer profile API."""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from fastapi import HTTPException

_DESIGNER_INFO_URL = "https://www.hi-run.com/api/designer/info"
_EMPLOYEE_CODE = re.compile(r"^H\d", re.IGNORECASE)


def designer_api_key() -> str:
    return (os.environ.get("HI_RUN_DESIGNER_API_KEY") or "").strip()


def normalize_designer_store(*values: str | None) -> str:
    for raw in values:
        text = str(raw or "").strip()
        if not text:
            continue
        if text.startswith("长沙"):
            return text
        if text.endswith("店"):
            return f"长沙{text}"
        return text
    return ""


def _normalize_case_pics(raw) -> list[dict[str, str]]:
    pics: list[dict[str, str]] = []
    if not isinstance(raw, list):
        return pics
    for row in raw:
        if not isinstance(row, dict):
            continue
        url = str(row.get("url") or "").strip()
        if not url:
            continue
        pics.append({"url": url, "alt": str(row.get("alt") or "").strip()[:120]})
        if len(pics) >= 20:
            break
    return pics


def normalize_designer_cases(raw) -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = []
    if not isinstance(raw, list):
        return cases
    for row in raw:
        if not isinstance(row, dict):
            continue
        loupan = str(row.get("loupan") or row.get("title") or "").strip()
        huxing = str(row.get("huxing") or "").strip()
        ztmianji = str(row.get("ztmianji") or "").strip()
        fengge = str(row.get("fengge") or "").strip()
        thumb = str(row.get("thumb") or "").strip()
        pics = _normalize_case_pics(row.get("pics"))
        if not thumb and pics:
            thumb = pics[0]["url"]
        subtitle_parts = [p for p in (loupan, huxing, f"{ztmianji}m²" if ztmianji else "", fengge) if p]
        cases.append(
            {
                "id": row.get("id"),
                "catid": row.get("catid"),
                "title": loupan or str(row.get("title") or "").strip(),
                "loupan": loupan,
                "thumb": thumb,
                "url": str(row.get("url") or "").strip(),
                "huxing": huxing,
                "ztmianji": ztmianji,
                "fengge": fengge,
                "subtitle": " - ".join(subtitle_parts),
                "inputtime": str(row.get("inputtime") or "").strip(),
                "pics": pics,
            }
        )
        if len(cases) >= 24:
            break
    return cases


def fetch_designer_info_sync(*, name: str, store: str) -> dict[str, Any]:
    api_key = designer_api_key()
    if not api_key:
        raise HTTPException(
            status_code=503,
            detail={"error": {"code": "DESIGNER_API_NOT_CONFIGURED", "message": "未配置 HI_RUN_DESIGNER_API_KEY"}},
        )
    clean_name = name.strip()
    clean_store = store.strip()
    if not clean_name:
        raise HTTPException(
            status_code=422,
            detail={"error": {"code": "DESIGNER_NAME_REQUIRED", "message": "设计师姓名不能为空"}},
        )
    query = urllib.parse.urlencode({"name": clean_name, "store": clean_store})
    req = urllib.request.Request(
        f"{_DESIGNER_INFO_URL}?{query}",
        headers={"X-API-Key": api_key, "User-Agent": "contentSwarm/1.0"},
    )
    try:
        raw = urllib.request.urlopen(req, timeout=30).read()
    except urllib.error.HTTPError as exc:
        raise HTTPException(
            status_code=502,
            detail={"error": {"code": "DESIGNER_API_HTTP_ERROR", "message": f"官网接口 HTTP {exc.code}"}},
        ) from exc
    except urllib.error.URLError as exc:
        raise HTTPException(
            status_code=502,
            detail={"error": {"code": "DESIGNER_API_UNREACHABLE", "message": "无法连接官网设计师接口"}},
        ) from exc

    try:
        payload = json.loads(raw.decode("utf-8"))
    except json.JSONDecodeError as exc:
        raise HTTPException(
            status_code=502,
            detail={"error": {"code": "DESIGNER_API_INVALID_JSON", "message": "官网返回非 JSON"}},
        ) from exc

    if not payload.get("status") or not payload.get("data"):
        msg = str(payload.get("msg") or "官网未返回设计师数据")
        raise HTTPException(
            status_code=404,
            detail={"error": {"code": "DESIGNER_NOT_FOUND", "message": msg}},
        )
    data = dict(payload["data"])
    if int(data.get("status") or 0) == 0:
        raise HTTPException(
            status_code=404,
            detail={"error": {"code": "DESIGNER_OFFLINE", "message": "设计师已下线"}},
        )
    return {
        "title": data.get("title") or "",
        "thumb": data.get("thumb") or "",
        "url": data.get("url") or "",
        "level_name": data.get("level_name") or "",
        "school": data.get("school") or "",
        "cynx": data.get("cynx") or "",
        "experience_years": data.get("experience_years"),
        "sjln": data.get("sjln") or "",
        "store_name": data.get("store_name") or "",
        "fengge": data.get("fengge") or "",
        "content": data.get("content") or "",
        "status": data.get("status"),
        "cases": normalize_designer_cases(data.get("cases") or data.get("case_list")),
    }


def looks_like_employee_code(value: str) -> bool:
    return bool(_EMPLOYEE_CODE.match((value or "").strip()))