"""
MinIO 存储工具函数
简化的存储操作辅助函数
"""

import mimetypes
import os
import uuid
from urllib.parse import urlparse

from fastapi import UploadFile
from yuxi.utils.upload_utils import read_upload_with_limit

from .client import aupload_file_to_minio, get_minio_client


def get_file_size(file_path: str) -> int:
    """获取文件大小"""
    return os.path.getsize(file_path)


def generate_unique_filename(original_name: str) -> str:
    """生成唯一的文件名"""
    name_parts = original_name.rsplit(".", 1)
    base_name = name_parts[0] if len(name_parts) == 2 else original_name
    extension = f".{name_parts[1]}" if len(name_parts) == 2 else ""
    return f"{base_name}_{uuid.uuid4().hex[:8]}{extension}"


async def upload_image_to_minio(
    upload: UploadFile,
    *,
    object_prefix: str,
    max_size_bytes: int,
    too_large_message: str,
) -> str:
    if not upload.content_type or not upload.content_type.startswith("image/"):
        raise ValueError("只能上传图片文件")

    file_content = await read_upload_with_limit(
        upload,
        max_size_bytes=max_size_bytes,
        too_large_message=too_large_message,
    )
    file_extension = upload.filename.rsplit(".", 1)[-1].lower() if upload.filename and "." in upload.filename else "jpg"
    object_name = f"{object_prefix.strip('/')}/{uuid.uuid4()}.{file_extension}"
    return await aupload_file_to_minio("public", object_name, file_content)


UNIT_GALLERY_IMAGE_MAX_BYTES = 20 * 1024 * 1024
UNIT_GALLERY_VIDEO_MAX_BYTES = 200 * 1024 * 1024
ESTATE_AERIAL_VIDEO_MAX_BYTES = 500 * 1024 * 1024
BUILDING_NEWS_VIDEO_MAX_BYTES = 80 * 1024 * 1024
UNIT_GALLERY_DOC_MAX_BYTES = 500 * 1024 * 1024
_UNIT_GALLERY_IMAGE_EXT = frozenset({"jpg", "jpeg", "png", "webp", "gif", "heic", "heif"})
_UNIT_GALLERY_VIDEO_EXT = frozenset({"mp4", "mov", "webm", "m4v"})
_UNIT_GALLERY_PDF_EXT = frozenset({"pdf"})
_UNIT_GALLERY_WORD_EXT = frozenset({"doc", "docx"})
_UNIT_GALLERY_EXCEL_EXT = frozenset({"xls", "xlsx"})
_UNIT_GALLERY_PPT_EXT = frozenset({"ppt", "pptx"})
_UNIT_GALLERY_CAD_EXT = frozenset({"dwg", "dxf"})


def _unit_gallery_file_extension(filename: str | None) -> str:
    if filename and "." in filename:
        return filename.rsplit(".", 1)[-1].lower()
    return ""


def classify_unit_gallery_upload(upload: UploadFile) -> str:
    """Return media kind for estate unit gallery uploads."""
    content_type = (upload.content_type or "").lower()
    if content_type.startswith("image/"):
        return "image"
    if content_type.startswith("video/"):
        return "video"
    if content_type == "application/pdf":
        return "pdf"
    if "spreadsheet" in content_type or "excel" in content_type:
        return "excel"
    if "word" in content_type or content_type == "application/msword":
        return "word"
    if "presentation" in content_type or "powerpoint" in content_type:
        return "ppt"
    if "dwg" in content_type or content_type in ("application/acad", "application/x-dwg"):
        return "cad"
    if "dxf" in content_type or content_type == "application/dxf":
        return "cad"
    ext = _unit_gallery_file_extension(upload.filename)
    if ext in _UNIT_GALLERY_VIDEO_EXT:
        return "video"
    if ext in _UNIT_GALLERY_IMAGE_EXT:
        return "image"
    if ext in _UNIT_GALLERY_PDF_EXT:
        return "pdf"
    if ext in _UNIT_GALLERY_WORD_EXT:
        return "word"
    if ext in _UNIT_GALLERY_EXCEL_EXT:
        return "excel"
    if ext in _UNIT_GALLERY_PPT_EXT:
        return "ppt"
    if ext in _UNIT_GALLERY_CAD_EXT:
        return "cad"
    raise ValueError(
        "支持图片、视频、PDF、Excel、Word、PPT、CAD（jpg/png/webp、mp4/mov/webm、pdf、xls/xlsx、doc/docx、ppt/pptx、dwg/dxf）"
    )


def _public_storage_site_path_once(url: str) -> str:
    raw = str(url or "").strip().split("?")[0].split("#")[0]
    if not raw:
        return raw
    if raw.startswith("/public/http://") or raw.startswith("/public/https://"):
        return _public_storage_site_path_once(raw[len("/public/") :])
    if raw.startswith("/public/"):
        return raw
    if raw.startswith("http://") or raw.startswith("https://"):
        try:
            path = urlparse(raw).path or ""
        except ValueError:
            return raw
        if path.startswith("/public/"):
            return path
        for marker in (
            "/images/estate-unit-gallery/",
            "/videos/estate-unit-gallery/",
            "/videos/estate-aerial/",
            "/files/estate-unit-gallery/",
            "/images/estate-",
            "/videos/estate-",
            "/files/estate-",
            "/estate-huxing/",
            "/estate-plans/",
        ):
            idx = path.find(marker)
            if idx >= 0:
                return f"/public{path[idx:]}"
        if path.startswith(("/images/", "/videos/", "/files/")):
            return f"/public{path}"
        return raw
    key = raw.lstrip("/")
    if key.startswith("public/"):
        return f"/{key}"
    return f"/public/{key}"


def public_storage_site_path(url: str) -> str:
    """将上传返回值统一为站点可访问的 ``/public/...`` 相对路径（与 Nginx 反代一致）。"""
    current = str(url or "").strip()
    for _ in range(8):
        nxt = _public_storage_site_path_once(current)
        if nxt == current:
            return nxt
        current = nxt
    return current


def _unit_gallery_storage_prefix(kind: str) -> str:
    if kind == "video":
        return "videos/estate-unit-gallery"
    if kind == "image":
        return "images/estate-unit-gallery"
    return "files/estate-unit-gallery"


def _building_news_storage_prefix(kind: str) -> str:
    if kind == "video":
        return "videos/estate-building-news"
    return "images/estate-building-news"


async def upload_unit_gallery_media_to_minio(upload: UploadFile) -> tuple[str, str]:
    """户型图库素材：OSS 为主存储并镜像 MinIO public，返回 (/public/..., media_kind)。"""
    from yuxi.storage.oss.client import OssStorageClient, is_oss_storage_enabled

    kind = classify_unit_gallery_upload(upload)
    if kind == "video":
        max_size = UNIT_GALLERY_VIDEO_MAX_BYTES
        too_large = "视频大小不能超过 200MB"
    elif kind == "image":
        max_size = UNIT_GALLERY_IMAGE_MAX_BYTES
        too_large = "图片大小不能超过 20MB"
    else:
        max_size = UNIT_GALLERY_DOC_MAX_BYTES
        too_large = "文件大小不能超过 500MB"
    file_content = await read_upload_with_limit(
        upload,
        max_size_bytes=max_size,
        too_large_message=too_large,
    )
    ext = _unit_gallery_file_extension(upload.filename)
    if not ext:
        ext = {"video": "mp4", "pdf": "pdf", "word": "docx", "excel": "xlsx", "ppt": "pptx"}.get(kind, "jpg")
    prefix = _unit_gallery_storage_prefix(kind)
    object_key = f"{prefix}/{uuid.uuid4()}.{ext}"
    guessed, _ = mimetypes.guess_type(object_key)
    content_type = (upload.content_type or guessed or "application/octet-stream").split(";", 1)[0]

    if is_oss_storage_enabled():
        oss = OssStorageClient()
        await oss.aupload_file("public", object_key, file_content, content_type=content_type)
        await oss.amake_object_public_read(oss.bucket, object_key)
        await get_minio_client().aupload_file("public", object_key, file_content, content_type=content_type)
    else:
        await get_minio_client().aupload_file("public", object_key, file_content, content_type=content_type)

    return public_storage_site_path(object_key), kind


async def upload_estate_aerial_video_to_minio(upload: UploadFile) -> tuple[str, int]:
    """楼盘航拍视频：写入 OSS public（并镜像 MinIO 供站点 /public/ 反代），最大 500MB。"""
    from yuxi.storage.oss.client import OssStorageClient, is_oss_storage_enabled

    if not is_oss_storage_enabled():
        raise ValueError("航拍视频须上传至 OSS，请确认对象存储已启用")

    ext = _unit_gallery_file_extension(upload.filename)
    if ext not in _UNIT_GALLERY_VIDEO_EXT:
        raise ValueError("仅支持 MP4、WebM、MOV 等视频格式")
    file_content = await read_upload_with_limit(
        upload,
        max_size_bytes=ESTATE_AERIAL_VIDEO_MAX_BYTES,
        too_large_message="航拍视频不能超过 500MB",
    )
    object_key = f"videos/estate-aerial/{uuid.uuid4()}.{ext}"
    guessed, _ = mimetypes.guess_type(object_key)
    content_type = (upload.content_type or guessed or "video/mp4").split(";", 1)[0]

    oss = OssStorageClient()
    await oss.aupload_file("public", object_key, file_content, content_type=content_type)
    await oss.amake_object_public_read(oss.bucket, object_key)
    await get_minio_client().aupload_file("public", object_key, file_content, content_type=content_type)

    return public_storage_site_path(object_key), len(file_content)


async def upload_building_news_media_to_minio(upload: UploadFile) -> tuple[str, str]:
    """楼盘动态配图：OSS/MinIO public，供小程序与 PC bundle 共用。"""
    from yuxi.storage.oss.client import OssStorageClient, is_oss_storage_enabled

    kind = classify_unit_gallery_upload(upload)
    if kind not in {"image", "video"}:
        raise ValueError("楼盘动态仅支持图片或视频")
    if kind == "video":
        max_size = BUILDING_NEWS_VIDEO_MAX_BYTES
        too_large = "视频大小不能超过 80MB"
    else:
        max_size = UNIT_GALLERY_IMAGE_MAX_BYTES
        too_large = "图片大小不能超过 20MB"
    file_content = await read_upload_with_limit(
        upload,
        max_size_bytes=max_size,
        too_large_message=too_large,
    )
    ext = _unit_gallery_file_extension(upload.filename)
    if not ext:
        ext = "mp4" if kind == "video" else "jpg"
    prefix = _building_news_storage_prefix(kind)
    object_key = f"{prefix}/{uuid.uuid4()}.{ext}"
    guessed, _ = mimetypes.guess_type(object_key)
    content_type = (upload.content_type or guessed or "application/octet-stream").split(";", 1)[0]

    if is_oss_storage_enabled():
        oss = OssStorageClient()
        await oss.aupload_file("public", object_key, file_content, content_type=content_type)
        await oss.amake_object_public_read(oss.bucket, object_key)
        await get_minio_client().aupload_file("public", object_key, file_content, content_type=content_type)
    else:
        await get_minio_client().aupload_file("public", object_key, file_content, content_type=content_type)

    return public_storage_site_path(object_key), kind


async def ensure_public_site_mirror(object_key: str) -> bool:
    """将 OSS public 前缀对象回填 MinIO public 桶，保证站点 ``/public/`` 反代可访问。"""
    from yuxi.storage.oss.client import OssStorageClient, is_oss_storage_enabled

    site = public_storage_site_path(object_key)
    if not site.startswith("/public/"):
        return False
    key = site[len("/public/") :]
    if not key or key.startswith("http://") or key.startswith("https://"):
        return False
    minio = get_minio_client()
    if minio.file_exists("public", key):
        return True
    if not is_oss_storage_enabled():
        return False
    oss = OssStorageClient()
    if not oss.file_exists("public", key):
        return False
    data = await oss.adownload_file("public", key)
    guessed, _ = mimetypes.guess_type(key)
    await minio.aupload_file("public", key, data, content_type=guessed or "application/octet-stream")
    return minio.file_exists("public", key)
