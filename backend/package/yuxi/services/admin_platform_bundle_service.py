from __future__ import annotations

import json
import uuid
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import flag_modified

from yuxi.storage.postgres.models_content import AdminPlatformBundle
from yuxi.utils.datetime_utils import utc_now_naive

BUNDLE_ROW_ID = "global"
LIST_DATASETS = ("buildingNews", "buildingSweeps", "unitGalleries", "unitGalleryImages", "unitGalleryLinks")
TOMBSTONE_KEY = "deletedRowIds"


def _door_key(row: dict) -> tuple[str, str]:
    return (str(row.get("buildingId") or ""), str(row.get("doorNo") or "").strip())


def _drop_blank_id_duplicates(rows: list) -> list:
    """同一楼盘同一门牌已有编号时，丢掉没有编号的重复行。"""
    real = {
        _door_key(row)
        for row in rows
        if isinstance(row, dict) and row.get("id") not in (None, "") and _door_key(row)[1]
    }
    kept: list = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        door = _door_key(row)
        if row.get("id") in (None, "") and door[1] and door in real:
            continue
        kept.append(row)
    return kept


def _id_list(*groups) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for group in groups:
        if not isinstance(group, list):
            continue
        for item in group:
            key = "" if item is None else str(item).strip()
            if not key or key in seen:
                continue
            seen.add(key)
            result.append(key)
    return result


def _merge_tombstones(current, incoming) -> dict[str, list[str]]:
    current = current if isinstance(current, dict) else {}
    incoming = incoming if isinstance(incoming, dict) else {}
    merged: dict[str, list[str]] = {}
    for name in set(current) | set(incoming):
        ids = _id_list(incoming.get(name), current.get(name))
        if ids:
            merged[name] = ids
    return merged


def _without_tombstones(rows: list, ids: list[str] | None) -> list:
    blocked = set(ids or [])
    if not blocked:
        return rows
    return [row for row in rows if str(row.get("id")) not in blocked]


def merge_bundle_payload(current: dict | None, incoming: dict | None) -> dict:
    """合并两端新增的记录，并去掉已经删除的编号。"""
    current = current if isinstance(current, dict) else {}
    incoming = incoming if isinstance(incoming, dict) else {}
    merged = dict(current)
    tombstones = _merge_tombstones(current.get(TOMBSTONE_KEY), incoming.get(TOMBSTONE_KEY))
    for key, value in incoming.items():
        if key == TOMBSTONE_KEY:
            continue
        if key in LIST_DATASETS and isinstance(value, list):
            current_rows = merged.get(key) if isinstance(merged.get(key), list) else []
            merged[key] = _merge_rows(current_rows, value)
        else:
            merged[key] = value
    for key in LIST_DATASETS:
        rows = merged.get(key)
        if isinstance(rows, list):
            merged[key] = _without_tombstones(rows, tombstones.get(key))
    if tombstones:
        merged[TOMBSTONE_KEY] = tombstones
    return merged


def _merge_rows(current: list, incoming: list) -> list:
    """保留两端各自新增的记录。同一 id 以本次提交为准。"""
    merged: list = []
    seen: set[str] = set()
    for row in list(incoming or []) + list(current or []):
        if not isinstance(row, dict):
            continue
        raw_id = row.get("id")
        key = json.dumps(row, ensure_ascii=False, sort_keys=True) if raw_id in (None, "") else str(raw_id)
        if key in seen:
            continue
        seen.add(key)
        merged.append(row)
    return _drop_blank_id_duplicates(merged)


class AdminPlatformBundleBody(BaseModel):
    bundle: dict[str, Any] = Field(default_factory=dict)


async def get_admin_platform_bundle(db: AsyncSession) -> dict[str, Any]:
    row = await db.get(AdminPlatformBundle, BUNDLE_ROW_ID)
    if row is None or not row.payload:
        return {"bundle": {}, "updatedAt": None}
    return {"bundle": row.payload, "updatedAt": row.updated_at.isoformat() if row.updated_at else None}


async def list_unit_gallery_images_from_bundle(db: AsyncSession, folder_id: str) -> list[dict[str, Any]]:
    """户型图库图片：与 PC localStorage / 小程序 uni.storage 同源（admin_platform_bundles）。"""
    from yuxi.storage.minio.utils import public_storage_site_path

    data = await get_admin_platform_bundle(db)
    bundle = data.get("bundle") if isinstance(data.get("bundle"), dict) else {}
    rows = bundle.get("unitGalleryImages") if isinstance(bundle.get("unitGalleryImages"), list) else []
    fid = str(folder_id or "").strip()
    if not fid:
        return []
    out = []
    for row in rows:
        if not isinstance(row, dict) or str(row.get("folderId") or "") != fid:
            continue
        url = public_storage_site_path(str(row.get("url") or ""))
        out.append({**row, "url": url} if url else dict(row))
    return out


async def list_unit_galleries_from_bundle(
    db: AsyncSession,
    building_id: str,
    *,
    unit_id: str | None = None,
) -> list[dict[str, Any]]:
    """户型图库文件夹列表（PC / 小程序同源 admin_platform_bundles.unitGalleries）。"""
    data = await get_admin_platform_bundle(db)
    bundle = data.get("bundle") if isinstance(data.get("bundle"), dict) else {}
    rows = bundle.get("unitGalleries") if isinstance(bundle.get("unitGalleries"), list) else []
    bid = str(building_id or "").strip()
    if not bid:
        return []
    uid = str(unit_id or "").strip() if unit_id is not None else ""
    scoped: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        if str(row.get("buildingId") or "") != bid:
            continue
        if unit_id is not None and str(row.get("unitId") or "") != uid:
            continue
        scoped.append(row)
    scoped.sort(key=lambda item: str(item.get("name") or ""))
    return scoped


def _gallery_link_uploaded_at() -> str:
    now = utc_now_naive()
    return now.strftime("%Y%m%d %H:%M:%S")


def _normalize_gallery_link_url(url: str) -> str:
    raw = str(url or "").strip()
    if not raw:
        return ""
    if raw.lower().startswith(("http://", "https://")):
        return raw
    return f"https://{raw.lstrip('/')}"


async def append_unit_gallery_link_to_bundle(
    db: AsyncSession,
    *,
    folder_id: str,
    building_id: str,
    material_type: str,
    url: str,
    uploader: str,
    updated_by: str | None = None,
) -> dict[str, Any]:
    fid = str(folder_id or "").strip()
    bid = str(building_id or "").strip()
    link_url = _normalize_gallery_link_url(url)
    if not fid or not bid or not link_url:
        raise ValueError("folderId、buildingId 与链接不能为空")
    material = str(material_type or "毛坯图").strip()[:32] or "毛坯图"
    entry = {
        "id": f"ugl-{uuid.uuid4().hex}",
        "folderId": fid,
        "buildingId": bid,
        "materialType": material,
        "url": link_url[:500],
        "uploadedAt": _gallery_link_uploaded_at(),
        "uploader": (uploader or "当前用户")[:80],
    }
    row = await db.get(AdminPlatformBundle, BUNDLE_ROW_ID)
    payload = dict(row.payload) if row and isinstance(row.payload, dict) else {}
    links = [item for item in (payload.get("unitGalleryLinks") or []) if isinstance(item, dict)]
    links.insert(0, entry)
    payload["unitGalleryLinks"] = links
    await put_admin_platform_bundle(db, payload, updated_by=updated_by or "")
    return {"link": entry}


async def list_unit_gallery_links_from_bundle(db: AsyncSession, folder_id: str) -> list[dict[str, Any]]:
    """户型图库外链，与 PC localStorage / 小程序 bundle 同源。"""
    data = await get_admin_platform_bundle(db)
    bundle = data.get("bundle") if isinstance(data.get("bundle"), dict) else {}
    rows = bundle.get("unitGalleryLinks") if isinstance(bundle.get("unitGalleryLinks"), list) else []
    fid = str(folder_id or "").strip()
    if not fid:
        return []
    return [row for row in rows if isinstance(row, dict) and str(row.get("folderId") or "") == fid]


async def put_admin_platform_bundle(
    db: AsyncSession,
    bundle: dict[str, Any],
    *,
    updated_by: str | None = None,
    ignore_keys: tuple[str, ...] = (),
) -> dict:
    if not isinstance(bundle, dict):
        raise ValueError("bundle must be an object")
    if ignore_keys:
        bundle = {key: value for key, value in bundle.items() if key not in ignore_keys}
    row = await db.get(AdminPlatformBundle, BUNDLE_ROW_ID)
    now = utc_now_naive()
    if row is None:
        row = AdminPlatformBundle(
            id=BUNDLE_ROW_ID,
            payload=bundle,
            updated_by=updated_by or "",
            updated_at=now,
        )
        db.add(row)
    else:
        row.payload = merge_bundle_payload(row.payload, bundle)
        flag_modified(row, "payload")
        row.updated_by = updated_by or row.updated_by or ""
        row.updated_at = now
    await db.commit()
    await db.refresh(row)
    return {"ok": True, "updatedAt": row.updated_at.isoformat() if row.updated_at else None}


async def ensure_admin_platform_bundle_table(db: AsyncSession) -> None:
    """轻量建表（与 estate_buildings 等同源部署习惯）。"""
    from sqlalchemy import text

    await db.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS admin_platform_bundles (
                id VARCHAR(32) PRIMARY KEY,
                payload JSON NOT NULL DEFAULT '{}',
                updated_by VARCHAR(64) NOT NULL DEFAULT '',
                updated_at TIMESTAMP WITHOUT TIME ZONE
            )
            """
        )
    )
    await db.commit()