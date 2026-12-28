"""视频封面出图后检查文字是否越出安全区。图文 3:4 封面不走这里。"""

from __future__ import annotations

import io
from typing import Any

from PIL import Image

VIDEO_COVER_SAFE_INSET = 0.12
VIDEO_COVER_MIN_FONT = 40
VIDEO_COVER_OVERFLOW_MIN_FONT = 16
_POSITION_OVERFLOW_SCALE = 0.9
_MIN_CONFIDENCE = 0.5
_BRAND_MARKS = ("hirun", "鸿扬家装", "鸿扬")
_OCR: Any = None


class VideoCoverOverflowError(ValueError):
    pass


def _ocr_parser():
    global _OCR
    if _OCR is None:
        from yuxi.knowledge.parser.rapid_ocr import RapidOCRParser

        _OCR = RapidOCRParser()
    return _OCR


def _box_extents(box: Any) -> tuple[float, float, float, float] | None:
    try:
        xs = [float(point[0]) for point in box]
        ys = [float(point[1]) for point in box]
    except (TypeError, ValueError, IndexError):
        return None
    if not xs or not ys:
        return None
    return min(xs), min(ys), max(xs), max(ys)


def _is_brand_watermark(text: str) -> bool:
    compact = "".join(text.split()).lower()
    return any(mark in compact for mark in _BRAND_MARKS)


def overflowing_cover_texts(
    blocks: list[dict[str, Any]],
    *,
    width: int,
    height: int,
    inset: float = VIDEO_COVER_SAFE_INSET,
) -> list[str]:
    left = width * inset
    right = width * (1 - inset)
    top = height * inset
    bottom = height * (1 - inset)
    overflows: list[str] = []
    for block in blocks:
        text = str(block.get("text") or "").strip()
        if not text or _is_brand_watermark(text):
            continue
        confidence = block.get("confidence")
        if confidence is not None and float(confidence) < _MIN_CONFIDENCE:
            continue
        extents = _box_extents(block.get("box"))
        if extents is None:
            continue
        x0, y0, x1, y1 = extents
        if x0 < left or y0 < top or x1 > right or y1 > bottom:
            overflows.append(text)
    return overflows


def read_cover_text_blocks(png_bytes: bytes) -> list[dict[str, Any]]:
    try:
        image = Image.open(io.BytesIO(png_bytes)).convert("RGB")
        result = _ocr_parser().process_image_result(image)
    except Exception as exc:
        raise VideoCoverOverflowError("封面文字检查失败，请确认 OCR 模型可用") from exc
    return list(result.get("blocks") or [])


def _block_fit_scale(
    extents: tuple[float, float, float, float],
    *,
    width: int,
    height: int,
    inset: float,
) -> float:
    """只按文字框本身是否大于安全区来缩小。框能放下、只是位置偏了时，不缩小字号。"""
    safe_w = width * (1 - 2 * inset)
    safe_h = height * (1 - 2 * inset)
    x0, y0, x1, y1 = extents
    box_w = max(1.0, x1 - x0)
    box_h = max(1.0, y1 - y0)
    return max(0.0, min(1.0, safe_w / box_w, safe_h / box_h))


def _copy_key(text: str) -> str:
    return "".join(char for char in text if char.isalnum() or "\u4e00" <= char <= "\u9fff")


def _belongs_to_copy(block_text: str, copy: str) -> bool:
    block_key = _copy_key(block_text)
    copy_key = _copy_key(copy)
    if not block_key or not copy_key:
        return False
    return block_key in copy_key or copy_key in block_key


def scaled_cover_font_sizes(
    blocks: list[dict[str, Any]],
    *,
    width: int,
    height: int,
    title: str,
    subtitle: str,
    title_px: int,
    subtitle_px: int,
    inset: float = VIDEO_COVER_SAFE_INSET,
) -> tuple[int, int] | None:
    """文字越出安全区时，按超出比例回算字号。没有越界时返回 None。"""
    title_scale = 1.0
    subtitle_scale = 1.0
    overflowed = False
    unmatched_scale = 1.0
    for block in blocks:
        text = str(block.get("text") or "").strip()
        if not text or _is_brand_watermark(text):
            continue
        confidence = block.get("confidence")
        if confidence is not None and float(confidence) < _MIN_CONFIDENCE:
            continue
        extents = _box_extents(block.get("box"))
        if extents is None:
            continue
        x0, y0, x1, y1 = extents
        left = width * inset
        right = width * (1 - inset)
        top = height * inset
        bottom = height * (1 - inset)
        if not (x0 < left or y0 < top or x1 > right or y1 > bottom):
            continue
        overflowed = True
        scale = _block_fit_scale(extents, width=width, height=height, inset=inset)
        if scale >= 1:
            scale = _POSITION_OVERFLOW_SCALE
        if _belongs_to_copy(text, title):
            title_scale = min(title_scale, scale)
        elif _belongs_to_copy(text, subtitle):
            subtitle_scale = min(subtitle_scale, scale)
        else:
            unmatched_scale = min(unmatched_scale, scale)
    if not overflowed:
        return None
    if unmatched_scale < 1:
        title_scale = min(title_scale, unmatched_scale)
        subtitle_scale = min(subtitle_scale, unmatched_scale)
    next_title = int(title_px * title_scale)
    next_subtitle = int(subtitle_px * subtitle_scale)
    if next_title >= title_px and title_scale < 1:
        next_title = title_px - 1
    if next_subtitle >= subtitle_px and subtitle_scale < 1:
        next_subtitle = subtitle_px - 1
    if title_scale >= 1 and next_title >= title_px:
        next_title = title_px
    if subtitle_scale >= 1 and next_subtitle >= subtitle_px:
        next_subtitle = subtitle_px
    return next_title, next_subtitle


def inspect_video_cover_text(png_bytes: bytes) -> tuple[int, int, list[dict[str, Any]]]:
    image = Image.open(io.BytesIO(png_bytes))
    width, height = image.size
    return width, height, read_cover_text_blocks(png_bytes)


def assert_video_cover_text_inside_safe_zone(png_bytes: bytes) -> None:
    width, height, blocks = inspect_video_cover_text(png_bytes)
    overflows = overflowing_cover_texts(blocks, width=width, height=height)
    if overflows:
        shown = "、".join(overflows[:3])
        raise VideoCoverOverflowError(f"封面文字超出安全区：{shown}")


def next_video_cover_fonts_after_overflow(
    png_bytes: bytes,
    *,
    title: str,
    subtitle: str,
    title_px: int,
    subtitle_px: int,
) -> tuple[int, int] | None:
    width, height, blocks = inspect_video_cover_text(png_bytes)
    overflows = overflowing_cover_texts(blocks, width=width, height=height)
    if not overflows:
        return None
    scaled = scaled_cover_font_sizes(
        blocks,
        width=width,
        height=height,
        title=title,
        subtitle=subtitle,
        title_px=title_px,
        subtitle_px=subtitle_px,
    )
    shown = "、".join(overflows[:3])
    if scaled is None:
        raise VideoCoverOverflowError(f"封面文字超出安全区：{shown}")
    next_title, next_subtitle = scaled
    if next_title < VIDEO_COVER_MIN_FONT or next_subtitle < VIDEO_COVER_MIN_FONT:
        raise VideoCoverOverflowError(f"封面文字按比例缩小后仍小于 40 号：{shown}")
    next_title = max(VIDEO_COVER_OVERFLOW_MIN_FONT, next_title)
    next_subtitle = max(VIDEO_COVER_OVERFLOW_MIN_FONT, next_subtitle)
    if next_title >= title_px and next_subtitle >= subtitle_px:
        raise VideoCoverOverflowError(f"封面文字按比例缩小后仍超出安全区：{shown}")
    return next_title, next_subtitle
