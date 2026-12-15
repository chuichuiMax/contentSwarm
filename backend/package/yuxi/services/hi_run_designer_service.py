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


def normalize_designer_cases(items: list[Any] | None) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    for raw in items or []:
        if not isinstance(raw, dict):
            continue
        pics = raw.get("pics") if isinstance(raw.get("pics"), list) else []
        thumb = str(raw.get("thumb") or "").strip()
        if not thumb and pics and isinstance(pics[0], dict):
            thumb = str(pics[0].get("url") or "").strip()
        title = str(raw.get("title") or "").strip()
        if not title and not thumb:
            continue
        normalized.append(
            {
                "id": raw.get("id"),
                "title": title,
                "thumb": thumb,
                "url": str(raw.get("url") or "").strip(),
                "loupan": str(raw.get("loupan") or "").strip(),
                "fengge": str(raw.get("fengge") or "").strip(),
                "huxing": str(raw.get("huxing") or "").strip(),
                "ztmianji": str(raw.get("ztmianji") or "").strip(),
                "pics": pics,
            }
        )
    return normalized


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