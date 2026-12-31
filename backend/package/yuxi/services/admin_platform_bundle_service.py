from __future__ import annotations

import hashlib
import json
import re
import uuid
from datetime import UTC, datetime
from typing import Any

from yuxi.utils.datetime_utils import SHANGHAI_TZ

from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import flag_modified

from yuxi.services.material_library_service import DECORATION_GALLERY_DESIGN_STYLES
from yuxi.storage.postgres.models_content import AdminPlatformBundle
from yuxi.utils.datetime_utils import utc_now_naive

BUNDLE_ROW_ID = "global"
LIST_DATASETS = (
    "buildingNews",
    "buildingSweeps",
    "buildingSweepBlocks",
    "unitGalleries",
    "unitGalleryImages",
    "unitGalleryLinks",
    "plans",
)
TOMBSTONE_KEY = "deletedRowIds"

BUNDLE_SCOPE_LIGHT_OMIT = frozenset(
    {
        "unitGalleryImages",
        "unitGalleryLinks",
        "wiki",
        "wikiFiles",
        "wikiFavorites",
        "buildings",
    }
)

_LIST_DATASETS_BY_BUILDING_ID = frozenset(
    {
        "buildingNews",
        "buildingSweeps",
        "buildingSweepBlocks",
        "unitGalleries",
        "plans",
    }
)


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


def _plan_tombstone_keys(row: dict) -> list[str]:
    raw_id = row.get("id")
    if raw_id in (None, ""):
        return []
    rid = str(raw_id)
    scope = str(row.get("buildingId") or "").strip() or str(row.get("estate") or "").strip()
    if scope:
        return [f"{scope}::{rid}", rid]
    return [rid]


def _row_tombstoned(row: dict, blocked: set[str], *, dataset: str) -> bool:
    if dataset == "plans":
        return any(key in blocked for key in _plan_tombstone_keys(row))
    return str(row.get("id")) in blocked


def _without_tombstones(rows: list, ids: list[str] | None, *, dataset: str = "") -> list:
    blocked = set(ids or [])
    if not blocked:
        return rows
    return [
        row
        for row in rows
        if isinstance(row, dict) and not _row_tombstoned(row, blocked, dataset=dataset)
    ]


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
            key_fn = _plan_row_merge_key if key == "plans" else None
            merged[key] = _merge_rows(current_rows, value, key_fn=key_fn)
        else:
            merged[key] = value
    for key in LIST_DATASETS:
        rows = merged.get(key)
        if isinstance(rows, list):
            merged[key] = _without_tombstones(rows, tombstones.get(key), dataset=key)
    if tombstones:
        merged[TOMBSTONE_KEY] = tombstones
    return merged


_REVISION_KEYS = ("filledAt", "uploadedAt", "publishedAt", "updatedAt", "createdAt")
_LOOSE_DT = re.compile(
    r"^(\d{4})[./-]?(\d{1,2})[./-]?(\d{1,2})(?:\s+(\d{1,2}):(\d{2})(?::(\d{2}))?)?"
)


def _parse_loose_datetime(value: Any) -> float:
    s = str(value or "").strip()
    if not s:
        return 0.0
    m = _LOOSE_DT.match(s)
    if m:
        year, month, day, hour, minute, second = m.groups()
        hour = hour or "0"
        minute = minute or "0"
        second = second or "0"
        try:
            dt = datetime(
                int(year),
                int(month),
                int(day),
                int(hour),
                int(minute),
                int(second),
            )
            return dt.timestamp()
        except ValueError:
            return 0.0
    return 0.0


def _row_revision(row: dict) -> float:
    best = 0.0
    for key in _REVISION_KEYS:
        best = max(best, _parse_loose_datetime(row.get(key)))
    return best


def _pick_newer_row(left: dict, right: dict) -> dict:
    a = _row_revision(left)
    b = _row_revision(right)
    if a != b:
        return left if a > b else right
    return right


def _row_merge_key(row: dict) -> str:
    raw_id = row.get("id")
    if raw_id in (None, ""):
        return json.dumps(row, ensure_ascii=False, sort_keys=True)
    return str(raw_id)


def _plan_row_merge_key(row: dict) -> str:
    raw_id = row.get("id")
    if raw_id in (None, ""):
        return json.dumps(row, ensure_ascii=False, sort_keys=True)
    rid = str(raw_id)
    scope = str(row.get("buildingId") or "").strip() or str(row.get("estate") or "").strip()
    return f"{scope}::{rid}" if scope else rid


def _merge_rows(current: list, incoming: list, *, key_fn=None) -> list:
    """保留两端各自新增的记录；同一 id 取 filledAt 等时间戳较新的行（扫楼编辑跨端同步）。"""
    merge_key = key_fn or _row_merge_key
    by_key: dict[str, dict] = {}
    order: list[str] = []
    for row in list(incoming or []) + list(current or []):
        if not isinstance(row, dict):
            continue
        key = merge_key(row)
        if key in by_key:
            by_key[key] = _pick_newer_row(by_key[key], row)
            continue
        by_key[key] = row
        order.append(key)
    merged = [by_key[key] for key in order]
    return _drop_blank_id_duplicates(merged)


class AdminPlatformBundleBody(BaseModel):
    bundle: dict[str, Any] = Field(default_factory=dict)


def admin_platform_bundle_etag(
    updated_at: str | None,
    scope: str = "full",
    building_id: str | None = None,
) -> str:
    raw = f"{updated_at or ''}|{scope}|{building_id or ''}"
    return hashlib.sha256(raw.encode()).hexdigest()[:32]


def _filter_list_rows_for_building(rows: Any, building_id: str) -> list:
    if not isinstance(rows, list):
        return []
    bid = str(building_id or "").strip()
    if not bid:
        return list(rows)
    kept: list = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        if str(row.get("buildingId") or "").strip() == bid:
            kept.append(row)
    return kept


def slice_admin_platform_bundle(
    bundle: dict[str, Any],
    *,
    scope: str = "full",
    building_id: str | None = None,
) -> dict[str, Any]:
    """按 scope 裁剪 GET 体积；图册大图/链接走独立 folder API。"""
    if not isinstance(bundle, dict):
        return {}
    out = dict(bundle)
    if scope == "light":
        for key in BUNDLE_SCOPE_LIGHT_OMIT:
            out.pop(key, None)
    bid = str(building_id or "").strip()
    if bid:
        for key in _LIST_DATASETS_BY_BUILDING_ID:
            out[key] = _filter_list_rows_for_building(out.get(key), bid)
        news_rows = out.get("buildingNews")
        if isinstance(news_rows, list):
            news_ids = {str(row.get("id")) for row in news_rows if isinstance(row, dict) and row.get("id") not in (None, "")}
            media = out.get("buildingNewsMedia")
            if isinstance(media, dict) and news_ids:
                out["buildingNewsMedia"] = {
                    key: value for key, value in media.items() if str(key) in news_ids
                }
    return out


def resolve_admin_platform_bundle_get(
    payload: dict[str, Any],
    *,
    scope: str = "light",
    building_id: str | None = None,
    if_none_match: str | None = None,
) -> tuple[dict[str, Any] | None, int, dict[str, str]]:
    etag = admin_platform_bundle_etag(payload.get("updatedAt"), scope, building_id)
    headers = {"ETag": etag}
    client_etag = str(if_none_match or "").strip()
    if client_etag and client_etag == etag:
        return None, 304, headers
    bundle_source = payload.get("bundle") if isinstance(payload.get("bundle"), dict) else {}
    body = {
        "bundle": slice_admin_platform_bundle(bundle_source, scope=scope, building_id=building_id),
        "updatedAt": payload.get("updatedAt"),
        "etag": etag,
    }
    return body, 200, headers


async def get_admin_platform_bundle(db: AsyncSession) -> dict[str, Any]:
    row = await db.get(AdminPlatformBundle, BUNDLE_ROW_ID)
    if row is None or not row.payload:
        return {"bundle": {}, "updatedAt": None}
    return {"bundle": row.payload, "updatedAt": row.updated_at.isoformat() if row.updated_at else None}


async def get_unit_gallery_image_from_bundle(db: AsyncSession, image_id: str) -> dict[str, Any] | None:
    """按 ``unitGalleryImages[].id`` 查找单条户型图库素材。"""
    from yuxi.storage.minio.utils import public_storage_site_path

    iid = str(image_id or "").strip()
    if not iid:
        return None
    data = await get_admin_platform_bundle(db)
    bundle = data.get("bundle") if isinstance(data.get("bundle"), dict) else {}
    rows = bundle.get("unitGalleryImages") if isinstance(bundle.get("unitGalleryImages"), list) else []
    for row in rows:
        if not isinstance(row, dict) or str(row.get("id") or "") != iid:
            continue
        url = public_storage_site_path(str(row.get("url") or ""))
        return {**row, "url": url} if url else dict(row)
    return None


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


def _validate_unit_gallery_design_style(style: str) -> str:
    text = str(style or "").strip()
    if not text:
        return ""
    if text not in DECORATION_GALLERY_DESIGN_STYLES:
        raise ValueError("设计风格须与案例图库风格列表一致")
    return text[:64]


def _normalize_unit_gallery_link_remark(remark: str) -> str:
    return str(remark or "").strip()[:200]


async def append_unit_gallery_link_to_bundle(
    db: AsyncSession,
    *,
    folder_id: str,
    building_id: str,
    material_type: str,
    url: str,
    uploader: str,
    design_style: str = "",
    remark: str = "",
    updated_by: str | None = None,
) -> dict[str, Any]:
    fid = str(folder_id or "").strip()
    bid = str(building_id or "").strip()
    link_url = _normalize_gallery_link_url(url)
    if not fid or not bid or not link_url:
        raise ValueError("folderId、buildingId 与链接不能为空")
    material = str(material_type or "毛坯图").strip()[:32] or "毛坯图"
    design = _validate_unit_gallery_design_style(design_style)
    note = _normalize_unit_gallery_link_remark(remark)
    entry = {
        "id": f"ugl-{uuid.uuid4().hex}",
        "folderId": fid,
        "buildingId": bid,
        "materialType": material,
        "designStyle": design,
        "remark": note,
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


async def update_unit_gallery_link_in_bundle(
    db: AsyncSession,
    *,
    link_id: str,
    folder_id: str,
    material_type: str,
    url: str,
    design_style: str = "",
    remark: str = "",
    updated_by: str | None = None,
) -> dict[str, Any]:
    lid = str(link_id or "").strip()
    fid = str(folder_id or "").strip()
    link_url = _normalize_gallery_link_url(url)
    if not lid or not fid or not link_url:
        raise ValueError("linkId、folderId 与链接不能为空")
    material = str(material_type or "毛坯图").strip()[:32] or "毛坯图"
    design = _validate_unit_gallery_design_style(design_style)
    note = _normalize_unit_gallery_link_remark(remark)
    row = await db.get(AdminPlatformBundle, BUNDLE_ROW_ID)
    payload = dict(row.payload) if row and isinstance(row.payload, dict) else {}
    links = [item for item in (payload.get("unitGalleryLinks") or []) if isinstance(item, dict)]
    target_index = next(
        (index for index, item in enumerate(links) if str(item.get("id") or "").strip() == lid),
        None,
    )
    if target_index is None:
        raise ValueError("链接不存在")
    current = dict(links[target_index])
    if str(current.get("folderId") or "").strip() != fid:
        raise ValueError("链接不属于当前文件夹")
    current["materialType"] = material
    current["designStyle"] = design
    current["remark"] = note
    current["url"] = link_url[:500]
    current["updatedAt"] = _gallery_link_uploaded_at()
    links[target_index] = current
    payload["unitGalleryLinks"] = links
    await put_admin_platform_bundle(db, payload, updated_by=updated_by or "")
    return {"link": current}


UNIT_GALLERY_ROUGH_MATERIAL = "毛坯图"


def _unit_gallery_uploaded_at_utc_naive(value: Any) -> datetime | None:
    s = str(value or "").strip()
    if not s:
        return None
    m = _LOOSE_DT.match(s)
    if not m:
        return None
    year, month, day, hour, minute, second = m.groups()
    try:
        local = datetime(
            int(year),
            int(month),
            int(day),
            int(hour or "0"),
            int(minute or "0"),
            int(second or "0"),
            tzinfo=SHANGHAI_TZ,
        )
        return local.astimezone(UTC).replace(tzinfo=None)
    except ValueError:
        return None


def _traffic_event_in_range(
    moment: datetime | None,
    *,
    created_from: datetime | None,
    created_before: datetime | None,
) -> bool:
    if created_from is None and created_before is None:
        return True
    if moment is None:
        return False
    if created_from is not None and moment < created_from:
        return False
    if created_before is not None and moment >= created_before:
        return False
    return True


def count_unit_gallery_rough_uploads_by_owner(
    bundle: dict[str, Any],
    owner_uid_to_aliases: dict[str, set[str]],
    *,
    created_from: datetime | None = None,
    created_before: datetime | None = None,
) -> dict[str, int]:
    tombstones = bundle.get(TOMBSTONE_KEY) if isinstance(bundle.get(TOMBSTONE_KEY), dict) else {}
    blocked = set(tombstones.get("unitGalleryImages") or [])
    rows = bundle.get("unitGalleryImages") if isinstance(bundle.get("unitGalleryImages"), list) else []
    counts = {owner_uid: 0 for owner_uid in owner_uid_to_aliases}
    alias_to_owner: dict[str, str] = {}
    for owner_uid, aliases in owner_uid_to_aliases.items():
        for alias in aliases:
            if alias and alias not in alias_to_owner:
                alias_to_owner[alias] = owner_uid
    for row in rows:
        if not isinstance(row, dict):
            continue
        row_id = str(row.get("id") or "")
        if row_id and row_id in blocked:
            continue
        if str(row.get("materialType") or "").strip() != UNIT_GALLERY_ROUGH_MATERIAL:
            continue
        uploaded_at = _unit_gallery_uploaded_at_utc_naive(row.get("uploadedAt"))
        if not _traffic_event_in_range(uploaded_at, created_from=created_from, created_before=created_before):
            continue
        uploader = str(row.get("uploader") or "").strip().casefold()
        owner_uid = alias_to_owner.get(uploader)
        if owner_uid:
            counts[owner_uid] += 1
    return counts


async def list_unit_gallery_links_from_bundle(db: AsyncSession, folder_id: str) -> list[dict[str, Any]]:
    """户型图库外链，与 PC localStorage / 小程序 bundle 同源。"""
    data = await get_admin_platform_bundle(db)
    bundle = data.get("bundle") if isinstance(data.get("bundle"), dict) else {}
    rows = bundle.get("unitGalleryLinks") if isinstance(bundle.get("unitGalleryLinks"), list) else []
    fid = str(folder_id or "").strip()
    if not fid:
        return []
    return [row for row in rows if isinstance(row, dict) and str(row.get("folderId") or "") == fid]


def _unit_gallery_folder_belongs_to_building(folder_id: str, building_id: str) -> bool:
    fid = str(folder_id or "").strip()
    bid = str(building_id or "").strip()
    if not fid or not bid:
        return False
    return fid.startswith(f"ug-{bid}-")


async def unit_gallery_material_index_for_building(db: AsyncSession, building_id: str) -> dict[str, list[str]]:
    """按图册文件夹汇总已有素材类型（图片 + 漫游外链），供户型列表标签高亮。"""
    bid = str(building_id or "").strip()
    if not bid:
        return {}
    folders = await list_unit_galleries_from_bundle(db, bid)
    folder_ids = {str(row.get("id") or "").strip() for row in folders if str(row.get("id") or "").strip()}
    data = await get_admin_platform_bundle(db)
    bundle = data.get("bundle") if isinstance(data.get("bundle"), dict) else {}
    images = bundle.get("unitGalleryImages") if isinstance(bundle.get("unitGalleryImages"), list) else []
    links = bundle.get("unitGalleryLinks") if isinstance(bundle.get("unitGalleryLinks"), list) else []
    index: dict[str, set[str]] = {}

    def note(folder_id: object, material_type: object) -> None:
        fid = str(folder_id or "").strip()
        mat = str(material_type or "").strip()
        if not fid or not mat:
            return
        if fid not in folder_ids and not _unit_gallery_folder_belongs_to_building(fid, bid):
            return
        index.setdefault(fid, set()).add(mat)

    for row in images:
        if isinstance(row, dict):
            note(row.get("folderId"), row.get("materialType"))
    for row in links:
        if isinstance(row, dict):
            note(row.get("folderId"), row.get("materialType"))
    return {fid: sorted(mats) for fid, mats in sorted(index.items())}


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