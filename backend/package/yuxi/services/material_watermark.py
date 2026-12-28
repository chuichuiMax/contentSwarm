"""给指定图库的上传图片叠加鸿扬家装水印。"""

from __future__ import annotations

import io

from PIL import Image

from yuxi.config.app import config
from yuxi.image_design.brand_watermark import (
    LOGO_WIDTH_RATIO,
    apply_brand_logo_watermark,
    composite_brand_logo,
)

_LOGO_WIDTH_RATIO = LOGO_WIDTH_RATIO


def gallery_watermark_covers(
    *,
    category_id: str,
    owner_uid: str,
    parent_id: str | None = None,
) -> bool:
    """视频成片是否对该案例图库参考图叠加水印（与 watermark_upload_bytes 同一覆盖规则）。"""
    gallery_id, gallery_owner = config.resolve_material_watermark_gallery()
    if not gallery_id or owner_uid != gallery_owner:
        return False
    return category_id == gallery_id or (parent_id or "") == gallery_id


def render_gallery_watermark_overlay(width: int, height: int) -> bytes:
    """生成与案例图库同位置的透明 PNG，供 ffmpeg overlay 压到视频上。"""
    w, h = max(1, int(width)), max(1, int(height))
    image = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    composite_brand_logo(image)
    buf = io.BytesIO()
    image.save(buf, format="PNG")
    return buf.getvalue()


def gallery_watermark_covers(
    *,
    category_id: str,
    owner_uid: str,
    parent_id: str | None = None,
) -> bool:
    gallery_id, gallery_owner = config.resolve_material_watermark_gallery()
    covered = category_id == gallery_id or (parent_id or "") == gallery_id
    return bool(gallery_id) and owner_uid == gallery_owner and covered


def watermark_upload_bytes(
    data: bytes,
    *,
    category_id: str,
    owner_uid: str,
    parent_id: str | None = None,
) -> bytes:
    if not gallery_watermark_covers(category_id=category_id, owner_uid=owner_uid, parent_id=parent_id):
        return data
    return apply_gallery_watermark(data)


def render_gallery_watermark_overlay(width: int, height: int) -> bytes:
    image = Image.new("RGBA", (max(1, width), max(1, height)), (0, 0, 0, 0))
    _composite_logo(image)
    output = io.BytesIO()
    image.save(output, format="PNG")
    return output.getvalue()


def apply_gallery_watermark(data: bytes) -> bytes:
    return apply_brand_logo_watermark(data)
