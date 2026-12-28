"""楼盘公开媒体 URL：API 出站统一为站点 /public/ 路径（私有 OSS 不可直连）。"""

from __future__ import annotations

from typing import Any

from yuxi.storage.minio.utils import public_storage_site_path

_ESTATE_MEDIA_MARKERS = (
    "/estate-huxing/",
    "estate-huxing/",
    "/estate-plans/",
    "estate-plans/",
    "/images/estate-",
    "images/estate-",
    "/videos/estate-",
    "videos/estate-",
    "/files/estate-",
    "files/estate-",
)


def looks_like_estate_media_url(url: object) -> bool:
    raw = str(url or "").strip()
    if not raw:
        return False
    lower = raw.lower()
    return any(marker in lower for marker in _ESTATE_MEDIA_MARKERS)


def normalize_estate_media_url(url: object) -> str:
    raw = str(url or "").strip()
    if not raw or not looks_like_estate_media_url(raw):
        return raw
    if raw.startswith("/public/"):
        return raw.split("?")[0].split("#")[0]
    return public_storage_site_path(raw)


def estate_media_absolute_url(url: object, public_base_url: str) -> str:
    """小程序用：返回 ``https://站点/public/...``，避免前端用 OSS_PUBLIC_BASE_URL 拼私有桶直链。"""
    raw = str(url or "").strip().split("?")[0].split("#")[0]
    if not raw:
        return raw
    if raw.startswith("http://") or raw.startswith("https://"):
        lower = raw.lower()
        if "/public/" in lower and "aliyuncs.com" not in lower:
            return raw
    base = str(public_base_url or "").strip().rstrip("/")
    if not base:
        return normalize_estate_media_url(raw)
    site = normalize_estate_media_url(raw)
    if not looks_like_estate_media_url(site) and looks_like_estate_media_url(raw):
        site = public_storage_site_path(raw)
    if not looks_like_estate_media_url(site):
        return raw
    if not site.startswith("/public/"):
        site = public_storage_site_path(site)
    if site.startswith("/public/"):
        return f"{base}{site}"
    return site


def _absolutize_media_field(obj: dict[str, Any], public_base_url: str, *keys: str) -> None:
    for key in keys:
        if key not in obj:
            continue
        value = obj.get(key)
        if isinstance(value, str) and value.strip():
            obj[key] = estate_media_absolute_url(value, public_base_url)


def _absolutize_photo_album(photo_album: dict[str, Any], public_base_url: str) -> None:
    _absolutize_media_field(photo_album, public_base_url, "masterPlan", "master_plan")
    categories = photo_album.get("categories")
    if not isinstance(categories, list):
        return
    for cat in categories:
        if not isinstance(cat, dict):
            continue
        images = cat.get("images")
        if not isinstance(images, list):
            continue
        for item in images:
            if isinstance(item, dict):
                _absolutize_media_field(item, public_base_url, "image", "imageUrl", "url")


def prepare_estate_building_for_mp(
    building: dict[str, Any],
    public_base_url: str,
) -> dict[str, Any]:
    out = normalize_estate_building_api_dict(building)
    floor_plans = out.get("floorPlans")
    if isinstance(floor_plans, list):
        for row in floor_plans:
            if isinstance(row, dict):
                _absolutize_media_field(row, public_base_url, "image", "imageUrl")
    profile = out.get("detailProfile")
    if isinstance(profile, dict):
        photo = profile.get("photoAlbum")
        if isinstance(photo, dict):
            _absolutize_photo_album(photo, public_base_url)
        photo_snake = profile.get("photo_album")
        if isinstance(photo_snake, dict):
            _absolutize_photo_album(photo_snake, public_base_url)
    return out


_UNIT_GALLERY_MEDIA_KEYS = ("url", "image", "imageUrl", "thumb", "thumbnail", "cover", "poster")


def unit_gallery_mp_stored_url(url: object) -> str:
    """户型图库给小程序的地址保持 ``/public/...``，分享接口只接受这种相对路径。"""
    raw = str(url or "").strip()
    if not raw:
        return raw
    return public_storage_site_path(raw)


def prepare_unit_gallery_images_for_mp(
    images: list[dict[str, Any]],
    public_base_url: str = "",
) -> list[dict[str, Any]]:
    del public_base_url
    out: list[Any] = []
    for row in images:
        if not isinstance(row, dict):
            out.append(row)
            continue
        next_row = dict(row)
        for key in _UNIT_GALLERY_MEDIA_KEYS:
            value = next_row.get(key)
            if isinstance(value, str) and value.strip():
                next_row[key] = unit_gallery_mp_stored_url(value)
        out.append(next_row)
    return out


def _absolutize_media_url_strings(items: list[Any], public_base_url: str) -> list[Any]:
    out: list[Any] = []
    for item in items:
        if isinstance(item, str) and item.strip():
            out.append(estate_media_absolute_url(item, public_base_url))
        else:
            out.append(item)
    return out


def prepare_admin_platform_bundle_for_mp(
    bundle: dict[str, Any],
    public_base_url: str,
) -> dict[str, Any]:
    """小程序拉 bundle 时把楼盘动态/图库等存储 URL 改为站点可访问地址。"""
    if not isinstance(bundle, dict):
        return bundle
    out = dict(bundle)
    news_media = out.get("buildingNewsMedia")
    if isinstance(news_media, dict):
        mapped: dict[str, Any] = {}
        for key, value in news_media.items():
            if isinstance(value, list):
                mapped[key] = _absolutize_media_url_strings(value, public_base_url)
            else:
                mapped[key] = value
        out["buildingNewsMedia"] = mapped
    gallery_images = out.get("unitGalleryImages")
    if isinstance(gallery_images, list):
        out["unitGalleryImages"] = prepare_unit_gallery_images_for_mp(gallery_images, public_base_url)
    plans = out.get("plans")
    if isinstance(plans, list):
        prepared_plans: list[Any] = []
        for row in plans:
            if not isinstance(row, dict):
                prepared_plans.append(row)
                continue
            next_row = dict(row)
            for key in ("url", "fileUrl", "file_url", "cover", "thumbnail", "preview", "image"):
                if isinstance(next_row.get(key), str):
                    next_row[key] = estate_media_absolute_url(next_row[key], public_base_url)
            files = next_row.get("files")
            if isinstance(files, list):
                next_files: list[Any] = []
                for ent in files:
                    if not isinstance(ent, dict):
                        next_files.append(ent)
                        continue
                    file_row = dict(ent)
                    if isinstance(file_row.get("url"), str):
                        file_row["url"] = estate_media_absolute_url(
                            file_row["url"],
                            public_base_url,
                        )
                    next_files.append(file_row)
                next_row["files"] = next_files
            prepared_plans.append(next_row)
        out["plans"] = prepared_plans
    return out


def prepare_admin_platform_bundle_response_for_mp(
    payload: dict[str, Any],
    public_base_url: str,
) -> dict[str, Any]:
    bundle = payload.get("bundle")
    if not isinstance(bundle, dict):
        return payload
    return {**payload, "bundle": prepare_admin_platform_bundle_for_mp(bundle, public_base_url)}


def prepare_estate_buildings_payload_for_mp(
    payload: dict[str, Any],
    public_base_url: str,
) -> dict[str, Any]:
    buildings = payload.get("buildings")
    if not isinstance(buildings, list):
        return payload
    payload["buildings"] = [
        prepare_estate_building_for_mp(row, public_base_url) if isinstance(row, dict) else row for row in buildings
    ]
    return payload


def _normalize_media_field(obj: dict[str, Any], *keys: str) -> None:
    for key in keys:
        if key not in obj:
            continue
        value = obj.get(key)
        if isinstance(value, str) and value.strip():
            obj[key] = normalize_estate_media_url(value)


def _normalize_photo_album(photo_album: dict[str, Any]) -> None:
    _normalize_media_field(photo_album, "masterPlan", "master_plan")
    categories = photo_album.get("categories")
    if not isinstance(categories, list):
        return
    for cat in categories:
        if not isinstance(cat, dict):
            continue
        images = cat.get("images")
        if not isinstance(images, list):
            continue
        for item in images:
            if isinstance(item, dict):
                _normalize_media_field(item, "image", "imageUrl", "url")


def _normalize_detail_profile(profile: dict[str, Any]) -> dict[str, Any]:
    next_profile = dict(profile)
    photo = next_profile.get("photoAlbum")
    if isinstance(photo, dict):
        _normalize_photo_album(photo)
        next_profile["photoAlbum"] = photo
    photo_snake = next_profile.get("photo_album")
    if isinstance(photo_snake, dict):
        _normalize_photo_album(photo_snake)
        next_profile["photo_album"] = photo_snake
    return next_profile


def normalize_estate_building_api_dict(building: dict[str, Any]) -> dict[str, Any]:
    out = dict(building)
    floor_plans = out.get("floorPlans")
    if isinstance(floor_plans, list):
        normalized: list[Any] = []
        for row in floor_plans:
            if not isinstance(row, dict):
                normalized.append(row)
                continue
            fp = dict(row)
            _normalize_media_field(fp, "image", "imageUrl")
            normalized.append(fp)
        out["floorPlans"] = normalized
    profile = out.get("detailProfile")
    if isinstance(profile, dict):
        out["detailProfile"] = _normalize_detail_profile(profile)
    return out


def normalize_estate_building_api_buildings(buildings: list[dict[str, Any]]) -> None:
    for index, row in enumerate(buildings):
        if isinstance(row, dict):
            buildings[index] = normalize_estate_building_api_dict(row)
