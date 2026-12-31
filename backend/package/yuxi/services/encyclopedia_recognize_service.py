"""把鸿扬百科上传的文档整理成固定分段。"""

from __future__ import annotations

import html
import io
import json
import mimetypes
import os
import re
import shutil
import subprocess
import tempfile
import uuid
import zipfile
from pathlib import Path
from urllib.parse import urlparse
from xml.etree import ElementTree

import fitz
from docx import Document
from PIL import Image, ImageDraw, ImageFont
from langchain_core.messages import HumanMessage, SystemMessage
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pypdf import PdfReader
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import flag_modified

from yuxi.agents import load_chat_model
from yuxi.repositories.employee_repository import EmployeeRepository
from yuxi.repositories.user_repository import UserRepository
from yuxi.services.admin_platform_bundle_service import get_admin_platform_bundle
from yuxi.repositories.encyclopedia_file_repository import EncyclopediaFileRepository, EncyclopediaShareRepository
from yuxi.storage.minio.client import get_minio_client
from yuxi.storage.oss.client import OssStorageClient, is_oss_storage_enabled
from yuxi.storage.postgres.models_business import User

ENCYCLOPEDIA_MODEL = "deepseek:deepseek-flash"
MAX_SOURCE_CHARS = 16000
MAX_PARTS = 40
MAX_GROUPS = 30
MAX_ITEMS = 30
MAX_GALLERY_ITEMS = 50
MAX_GALLERY_IMAGES = MAX_GALLERY_ITEMS
MAX_GALLERY_IMAGE_BYTES = 100 * 1024 * 1024
MAX_GALLERY_VIDEO_BYTES = 1024 * 1024 * 1024
MAX_GALLERY_DOC_BYTES = 300 * 1024 * 1024
GALLERY_UPLOAD_TYPES: dict[str, tuple[str, str]] = {
    ".png": ("image", "image/png"),
    ".jpg": ("image", "image/jpeg"),
    ".jpeg": ("image", "image/jpeg"),
    ".webp": ("image", "image/webp"),
    ".mp4": ("video", "video/mp4"),
    ".mov": ("video", "video/quicktime"),
    ".webm": ("video", "video/webm"),
    ".pdf": ("pdf", "application/pdf"),
    ".doc": ("word", "application/msword"),
    ".docx": ("word", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
    ".xls": ("excel", "application/vnd.ms-excel"),
    ".xlsx": ("excel", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
    ".ppt": ("ppt", "application/vnd.ms-powerpoint"),
    ".pptx": ("ppt", "application/vnd.openxmlformats-officedocument.presentationml.presentation"),
    ".dwg": ("cad", "application/acad"),
    ".dxf": ("cad", "application/dxf"),
}
GALLERY_IMAGE_TYPES = {ext: ctype for ext, (kind, ctype) in GALLERY_UPLOAD_TYPES.items() if kind == "image"}


def _encyclopedia_object_name(raw: str) -> str:
    name = str(raw or "").lstrip("/")
    if name.startswith("public/"):
        return name[len("public/") :]
    return name


def encyclopedia_public_url(object_name: str) -> str:
    """百科图走站点 /public/，与 Nginx 反代 MinIO public 桶一致（OSS 开启时双写同 key）。"""
    key = _encyclopedia_object_name(object_name)
    return f"/public/{key}"


async def _ensure_encyclopedia_site_mirror(key: str) -> bool:
    """OSS 上的百科对象同步到 MinIO public，保证 /public/encyclopedia/... 可加载。"""
    minio = get_minio_client()
    if minio.file_exists("public", key):
        return True
    if not is_oss_storage_enabled():
        return False
    oss = OssStorageClient()
    if not oss.file_exists(oss.bucket, key):
        return False
    data = await oss.adownload_file(oss.bucket, key)
    guessed, _ = mimetypes.guess_type(key)
    await minio.aupload_file("public", key, data, content_type=guessed or "application/octet-stream")
    return minio.file_exists("public", key)


async def store_encyclopedia_object(object_name: str, data: bytes, *, content_type: str) -> str:
    key = _encyclopedia_object_name(object_name)
    if is_oss_storage_enabled():
        oss = OssStorageClient()
        await oss.aupload_file(oss.bucket, key, data, content_type=content_type)
        await oss.amake_object_public_read(oss.bucket, key)
        await get_minio_client().aupload_file("public", key, data, content_type=content_type)
    else:
        await get_minio_client().aupload_file("public", key, data, content_type=content_type)
    return encyclopedia_public_url(key)


def encyclopedia_storage_key(url: str) -> str | None:
    raw = str(url or "").strip().split("?", 1)[0].split("#", 1)[0]
    if not raw or raw == "pending":
        return None
    if raw.startswith("/public/"):
        if "/encyclopedia/" not in raw:
            return None
        return _encyclopedia_object_name(raw)
    if raw.startswith("http"):
        try:
            path = urlparse(raw).path.lstrip("/")
        except ValueError:
            return None
        return path if path.startswith("encyclopedia/") else None
    return None


async def encyclopedia_view_url(stored_url: str) -> str:
    """返回可加载地址：优先站点 /public/（与 Nginx 反代、小程序合法域名一致），否则预签名。"""
    key = encyclopedia_storage_key(stored_url)
    if not key:
        return str(stored_url or "")
    public_path = f"/public/{key}"
    if is_oss_storage_enabled():
        oss = OssStorageClient()
        if not oss.file_exists(oss.bucket, key):
            return str(stored_url or "")
        if await _ensure_encyclopedia_site_mirror(key):
            return public_path
        return oss.get_presigned_url(oss.bucket, key)
    if str(stored_url).startswith("/public/"):
        return str(stored_url)
    return encyclopedia_public_url(key)


async def _resolve_outline_urls(outline: dict) -> dict:
    data = dict(outline or {})
    images = data.get("images")
    if isinstance(images, list):
        resolved_images = []
        for row in images:
            if not isinstance(row, dict):
                resolved_images.append(row)
                continue
            url = str(row.get("url") or "")
            if not url or url == "pending":
                resolved_images.append(row)
                continue
            resolved_images.append({**row, "url": await encyclopedia_view_url(url)})
        data["images"] = resolved_images
    sheets = data.get("sheets")
    if isinstance(sheets, list):
        resolved_sheets = []
        for row in sheets:
            if not isinstance(row, dict):
                resolved_sheets.append(row)
                continue
            url = str(row.get("url") or "")
            if not url:
                resolved_sheets.append(row)
                continue
            resolved_sheets.append({**row, "url": await encyclopedia_view_url(url)})
        data["sheets"] = resolved_sheets
    return data


async def delete_encyclopedia_prefix(item_id: str) -> None:
    prefix = f"encyclopedia/{item_id}/"
    if is_oss_storage_enabled():
        oss = OssStorageClient()
        await oss.adelete_objects_by_prefix(oss.bucket, prefix)
    else:
        await get_minio_client().adelete_objects_by_prefix("public", prefix)


def _gallery_image_url_key(url: str) -> str:
    return str(url or "").strip().split("?", 1)[0].split("#", 1)[0]


async def _delete_public_storage_key(key: str) -> None:
    normalized = str(key or "").strip().lstrip("/")
    if not normalized or normalized.startswith("http"):
        return
    minio = get_minio_client()
    if minio.file_exists("public", normalized):
        await minio.adelete_file("public", normalized)
    if is_oss_storage_enabled():
        oss = OssStorageClient()
        if oss.file_exists("public", normalized):
            await oss.adelete_file("public", normalized)


async def delete_encyclopedia_gallery_image(db: AsyncSession, item_id: str, image_url: str) -> dict:
    repo = EncyclopediaFileRepository(db)
    item = await repo.get(item_id)
    if item is None or item.file_type != "gallery":
        raise ValueError("图库不存在")
    target = _gallery_image_url_key(image_url)
    if not target:
        raise ValueError("请指定要删除的图片")
    images = [row for row in (item.outline or {}).get("images") or [] if isinstance(row, dict)]
    kept = []
    removed: dict | None = None
    for row in images:
        row_url = _gallery_image_url_key(row.get("url"))
        if removed is None and row_url == target:
            removed = row
            continue
        kept.append(row)
    if removed is None:
        raise ValueError("图片不存在或已删除")
    storage_key = encyclopedia_storage_key(removed.get("url") or target)
    if storage_key:
        await _delete_public_storage_key(storage_key)
    outline = dict(item.outline or {})
    outline["images"] = kept
    item.outline = outline
    flag_modified(item, "outline")
    await db.flush()
    payload = item.to_dict()
    payload["outline"] = await _resolve_outline_urls(payload.get("outline") or {})
    return {"file": payload}


def extract_document_text(filename: str, data: bytes) -> str:
    name = (filename or "").lower()
    if name.endswith(".docx"):
        document = Document(io.BytesIO(data))
        blocks = [para.text.strip() for para in document.paragraphs if para.text.strip()]
        for table in document.tables:
            for row in table.rows:
                cells = [cell.text.strip() for cell in row.cells if cell.text.strip()]
                if cells:
                    blocks.append(" ".join(cells))
        return "\n".join(blocks).strip()
    if name.endswith(".pdf"):
        reader = PdfReader(io.BytesIO(data))
        return "\n".join((page.extract_text() or "").strip() for page in reader.pages).strip()
    if name.endswith(".pptx"):
        return _pptx_text(data)
    if name.endswith((".txt", ".md")):
        return data.decode("utf-8", errors="ignore").strip()
    if name.endswith(".doc"):
        raise ValueError("请将 Word 另存为 docx 后再上传")
    if name.endswith((".ppt",)):
        raise ValueError("请将 PPT 另存为 pptx 后再上传")
    raise ValueError("请上传 Word、PDF 或 PPT，图片和视频暂不能识别正文")


def _pptx_text(data: bytes) -> str:
    texts: list[str] = []
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        names = sorted(
            name
            for name in archive.namelist()
            if name.startswith("ppt/slides/slide") and name.endswith(".xml")
        )
        for name in names:
            root = ElementTree.fromstring(archive.read(name))
            for node in root.iter():
                if node.tag.endswith("}t") and node.text and node.text.strip():
                    texts.append(node.text.strip())
    return "\n".join(texts).strip()


def _chinese_heading(text: str) -> str:
    chars: list[str] = []
    for char in text or "":
        if "\u4e00" <= char <= "\u9fff" or char in "、，·":
            chars.append(char)
        elif chars and char.isspace():
            continue
        elif chars:
            break
    return "".join(chars).strip("、，· ")


def _page_banners(page) -> list[tuple[fitz.Rect, str]]:
    banners = []
    for drawing in page.get_drawings():
        fill = drawing.get("fill")
        rect = drawing.get("rect")
        if not fill or rect is None or rect.width < page.rect.width * 0.2 or rect.height > 40:
            continue
        red, green, blue = fill[:3]
        if not (red > 0.55 and green < 0.4 and blue < 0.4 and red > green + 0.2):
            continue
        pieces = []
        for block in page.get_text("dict").get("blocks") or []:
            if block.get("type") != 0:
                continue
            for line in block.get("lines") or []:
                for span in line.get("spans") or []:
                    if rect.intersects(fitz.Rect(span["bbox"])):
                        pieces.append((span["bbox"][0], span.get("text") or ""))
        title = _chinese_heading("".join(text for _, text in sorted(pieces)))
        if title:
            banners.append((fitz.Rect(rect), title))
    banners.sort(key=lambda item: (item[0].x0, item[0].y0))
    return banners


def _png_bytes(image: Image.Image) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format="PNG", optimize=True)
    return buffer.getvalue()


def _page_vertical_x(page) -> float | None:
    """页面中间、几乎贯穿全页的细竖线。"""
    width, height = page.rect.width, page.rect.height
    found = []
    for drawing in page.get_drawings():
        rect = drawing.get("rect")
        if rect is None or rect.width > 8 or rect.height < height * 0.55:
            continue
        x = (rect.x0 + rect.x1) / 2
        if width * 0.28 < x < width * 0.72:
            found.append(x)
    if not found:
        return None
    return min(found, key=lambda x: abs(x - width / 2))


def _raster_vertical_x(image: Image.Image) -> int | None:
    gray = image.convert("L")
    width, height = gray.size
    if width < 120 or height < 80:
        return None
    pixels = gray.load()
    y_start, y_end = int(height * 0.08), int(height * 0.92)
    sample_count = max(1, (y_end - y_start) // 2)
    best_x, best_score = None, 0
    for x in range(max(6, int(width * 0.28)), min(width - 6, int(width * 0.72))):
        score = 0
        for y in range(y_start, y_end, 2):
            center, left, right = pixels[x, y], pixels[x - 5, y], pixels[x + 5, y]
            if center + 12 < left and center + 12 < right:
                score += 1
        if score > best_score:
            best_x, best_score = x, score
    if best_x is None or best_score < sample_count * 0.35:
        return None
    return best_x


def _side_heading(page, clip) -> str:
    best = None
    for block in page.get_text("dict").get("blocks") or []:
        if block.get("type") != 0:
            continue
        for line in block.get("lines") or []:
            bbox = fitz.Rect(line["bbox"])
            if bbox.y0 > clip.y0 + clip.height * 0.45:
                continue
            center_x = (bbox.x0 + bbox.x1) / 2
            if center_x < clip.x0 - 1 or center_x > clip.x1 + 1:
                continue
            spans = line.get("spans") or []
            text = "".join((span.get("text") or "") for span in spans).strip()
            if not text or len(text) > 24 or "单击此处" in text or "点击添加" in text:
                continue
            size = max((span.get("size") or 0) for span in spans)
            if best is None or size > best[0]:
                best = (size, text)
    return _one_line(best[1]) if best else ""


def _sheets_from_page(page, number: int) -> list[dict]:
    scale = 1.6
    pixmap = page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)
    image = Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)
    split_x = _page_vertical_x(page)
    cut = int(split_x * scale) if split_x is not None else _raster_vertical_x(image)
    if cut is None or cut < image.width * 0.25 or cut > image.width * 0.75:
        title = _side_heading(page, page.rect) or f"第{number}页"
        return [{"title": title[:80], "data": _png_bytes(image)}]
    margin = 4
    left = image.crop((0, 0, max(1, cut - margin), image.height))
    right = image.crop((min(image.width - 1, cut + margin), 0, image.width, image.height))
    page_cut = page.rect.x0 + cut / scale
    left_clip = fitz.Rect(page.rect.x0, page.rect.y0, page_cut, page.rect.y1)
    right_clip = fitz.Rect(page_cut, page.rect.y0, page.rect.x1, page.rect.y1)
    return [
        {"title": (_side_heading(page, left_clip) or f"第{number}页左")[:80], "data": _png_bytes(left)},
        {"title": (_side_heading(page, right_clip) or f"第{number}页右")[:80], "data": _png_bytes(right)},
    ]


def _collect_titled_sheets(document) -> tuple[list[dict], set[int]]:
    located = [(page_index, rect, title) for page_index, page in enumerate(document) for rect, title in _page_banners(page)]
    if not located:
        return [], set()
    columns: list[list[float]] = []
    for _, rect, _title in located:
        cluster = next((item for item in columns if abs(item[0] - rect.x0) < 80), None)
        if cluster is None:
            columns.append([rect.x0, rect.x1])
        else:
            cluster[0] = min(cluster[0], rect.x0)
            cluster[1] = max(cluster[1], rect.x1)
    columns.sort(key=lambda item: item[0])
    top = min(rect.y0 for _page_index, rect, _title in located)
    sheets: list[dict] = []
    current: dict | None = None
    used_pages: set[int] = set()
    for page_index, page in enumerate(document):
        banners = _page_banners(page)
        bottom = page.rect.height - 12
        for x0, x1 in columns:
            column_banners = [(rect, title) for rect, title in banners if abs(rect.x0 - x0) < 80]
            column_banners.sort(key=lambda item: item[0].y0)
            cursor = top
            for rect, title in column_banners:
                if current is not None and rect.y0 > cursor + 8:
                    current["clips"].append((page_index, fitz.Rect(x0, cursor, x1, rect.y0)))
                    used_pages.add(page_index)
                if current is None or current["title"] != title:
                    current = {"title": title, "clips": []}
                    sheets.append(current)
                cursor = rect.y0
            if current is not None and bottom > cursor + 8:
                current["clips"].append((page_index, fitz.Rect(x0, cursor, x1, bottom)))
                used_pages.add(page_index)
    rendered = []
    for sheet in sheets:
        images = []
        for page_index, clip in sheet["clips"]:
            if clip.height < 12 or clip.width < 12:
                continue
            pixmap = document[page_index].get_pixmap(matrix=fitz.Matrix(1.6, 1.6), clip=clip, alpha=False)
            images.append(Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples))
        if not images:
            continue
        width = max(image.width for image in images)
        gap = 8
        height = sum(image.height for image in images) + gap * (len(images) - 1)
        canvas = Image.new("RGB", (width, height), "white")
        offset = 0
        for image in images:
            canvas.paste(image, (0, offset))
            offset += image.height + gap
        rendered.append({"title": sheet["title"], "data": _png_bytes(canvas)})
    return rendered, used_pages


def split_pdf_by_title(data: bytes) -> list[dict]:
    """按红色标题条把 PDF 裁成一张张图片，同一标题跨栏、跨页会拼在一起。"""
    document = fitz.open(stream=data, filetype="pdf")
    try:
        sheets, _used = _collect_titled_sheets(document)
        return sheets
    finally:
        document.close()


def split_pdf_document(data: bytes) -> list[dict]:
    """有红色标题就按标题拆；没有标题的页面直接成图，中间竖线再拆成左右两张。"""
    document = fitz.open(stream=data, filetype="pdf")
    try:
        titled, used = _collect_titled_sheets(document)
        first_used = min(used) if used else len(document)
        before, after = [], []
        for index, page in enumerate(document):
            if index in used:
                continue
            piece = _sheets_from_page(page, index + 1)
            (before if index < first_used else after).extend(piece)
        return before + titled + after
    finally:
        document.close()


def _one_line(text: str) -> str:
    return " ".join(str(text or "").replace("\n", " ").split())[:80]


def _pptx_slide_titles(data: bytes) -> list[str]:
    presentation = Presentation(io.BytesIO(data))
    titles = []
    for index, slide in enumerate(presentation.slides, start=1):
        text = ""
        if slide.shapes.title is not None:
            text = slide.shapes.title.text or ""
        if not text.strip():
            found = []
            for shape in slide.shapes:
                if getattr(shape, "has_text_frame", False) and shape.text_frame.text.strip():
                    found.append((shape.top, shape.text_frame.text))
            if found:
                text = sorted(found)[0][1]
        titles.append(_one_line(text) or f"第{index}页")
    return titles


def _office_to_pdf(data: bytes, suffix: str) -> bytes | None:
    if shutil.which("soffice") is None:
        return None
    with tempfile.TemporaryDirectory() as folder:
        folder_path = Path(folder)
        source = folder_path / f"upload{suffix}"
        source.write_bytes(data)
        env = os.environ.copy()
        env["SAL_USE_VCLPLUGIN"] = "svp"
        try:
            result = subprocess.run(
                [
                    "soffice",
                    "--headless",
                    "--norestore",
                    "--nolockcheck",
                    f"-env:UserInstallation={(folder_path / 'profile').as_uri()}",
                    "--convert-to",
                    "pdf",
                    "--outdir",
                    str(folder_path),
                    str(source),
                ],
                capture_output=True,
                text=True,
                env=env,
                timeout=180,
            )
        except subprocess.TimeoutExpired as exc:
            raise ValueError("PPT 转图片超时，请改用 PDF 上传") from exc
        pdf = folder_path / "upload.pdf"
        if result.returncode != 0 or not pdf.is_file():
            detail = (result.stderr or result.stdout or "").strip()[-200:]
            raise ValueError(f"PPT 转图片失败：{detail or '转换没有生成 PDF'}")
        return pdf.read_bytes()


def _cjk_font(size: int):
    for path in (
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        r"C:\Windows\Fonts\msyh.ttc",
        r"C:\Windows\Fonts\simsun.ttc",
    ):
        if os.path.exists(path):
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def _paint_pptx_shapes(canvas: Image.Image, draw: ImageDraw.ImageDraw, shapes, origin_x: int, origin_y: int, emu_px) -> None:
    for shape in shapes:
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            _paint_pptx_shapes(canvas, draw, shape.shapes, origin_x + int(shape.left), origin_y + int(shape.top), emu_px)
            continue
        left, top = emu_px(origin_x + int(shape.left)), emu_px(origin_y + int(shape.top))
        width, height = max(1, emu_px(int(shape.width))), max(1, emu_px(int(shape.height)))
        if shape.shape_type == MSO_SHAPE_TYPE.PICTURE:
            image = Image.open(io.BytesIO(shape.image.blob)).convert("RGBA")
            image = image.resize((width, height))
            canvas.paste(image, (left, top), image)
            continue
        if not getattr(shape, "has_text_frame", False):
            continue
        y = top
        for paragraph in shape.text_frame.paragraphs:
            text = "".join(run.text for run in paragraph.runs) or paragraph.text or ""
            text = text.strip()
            if not text:
                continue
            point = 16
            if paragraph.runs and paragraph.runs[0].font.size is not None:
                point = max(10, int(paragraph.runs[0].font.size.pt))
            draw.text((left, y), text, fill=(31, 35, 41), font=_cjk_font(point))
            y += point + 6


def _pptx_vertical_x(slide, slide_width: int, slide_height: int) -> int | None:
    found = []

    def walk(shapes):
        for shape in shapes:
            if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
                walk(shape.shapes)
                continue
            if int(shape.height) < slide_height * 0.55 or int(shape.width) > max(slide_width * 0.04, 120000):
                continue
            x = int(shape.left) + int(shape.width) / 2
            if slide_width * 0.28 < x < slide_width * 0.72:
                found.append(x)

    walk(slide.shapes)
    if not found:
        return None
    return int(min(found, key=lambda x: abs(x - slide_width / 2)))


def _pptx_side_title(slide, split_x: int, slide_width: int, side: str, fallback: str) -> str:
    best = None
    for shape in slide.shapes:
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP or not getattr(shape, "has_text_frame", False):
            continue
        if int(shape.width) > slide_width * 0.7:
            continue
        center = int(shape.left) + int(shape.width) / 2
        on_side = center < split_x if side == "左" else center > split_x
        if not on_side:
            continue
        text = _one_line(shape.text_frame.text)
        if not text or len(text) > 24 or "单击此处" in text or "点击添加" in text:
            continue
        if best is None or int(shape.top) < best[0]:
            best = (int(shape.top), text)
    return best[1] if best else fallback


def _render_pptx_slides(data: bytes, titles: list[str]) -> list[dict]:
    presentation = Presentation(io.BytesIO(data))
    dpi = 120

    def emu_px(value: int) -> int:
        return int(value / 914400 * dpi)

    slide_width = int(presentation.slide_width)
    slide_height = int(presentation.slide_height)
    width = max(1, emu_px(slide_width))
    height = max(1, emu_px(slide_height))
    sheets = []
    for index, slide in enumerate(presentation.slides, start=1):
        canvas = Image.new("RGB", (width, height), "white")
        _paint_pptx_shapes(canvas, ImageDraw.Draw(canvas), slide.shapes, 0, 0, emu_px)
        title = titles[index - 1] if index - 1 < len(titles) else f"第{index}页"
        split_x = _pptx_vertical_x(slide, slide_width, slide_height)
        cut = emu_px(split_x) if split_x is not None else _raster_vertical_x(canvas)
        if cut is None or cut < width * 0.25 or cut > width * 0.75:
            sheets.append({"title": (title or f"第{index}页")[:80], "data": _png_bytes(canvas)})
            continue
        margin = 4
        left = canvas.crop((0, 0, max(1, cut - margin), height))
        right = canvas.crop((min(width - 1, cut + margin), 0, width, height))
        split_emu = split_x if split_x is not None else int(cut / width * slide_width)
        sheets.append({"title": _pptx_side_title(slide, split_emu, slide_width, "左", f"第{index}页左")[:80], "data": _png_bytes(left)})
        sheets.append({"title": _pptx_side_title(slide, split_emu, slide_width, "右", f"第{index}页右")[:80], "data": _png_bytes(right)})
    return sheets


def split_presentation_by_title(filename: str, data: bytes) -> list[dict]:
    """PPT 只拆成标题和对应图片，不整理文字段落。"""
    suffix = ".pptx" if (filename or "").lower().endswith(".pptx") else ".ppt"
    titles = _pptx_slide_titles(data) if suffix == ".pptx" else []
    pdf = _office_to_pdf(data, suffix)
    if pdf is None:
        if suffix != ".pptx":
            raise ValueError("请将 PPT 另存为 pptx 后再上传")
        sheets = _render_pptx_slides(data, titles)
    else:
        sheets = split_pdf_document(pdf)
    if not sheets:
        raise ValueError("没有识别到幻灯片，无法拆成图片")
    return sheets


def _clean_items(raw_items) -> list[dict]:
    items: list[dict] = []
    if not isinstance(raw_items, list):
        return items
    for item in raw_items:
        if isinstance(item, str):
            item = {"title": item, "content": ""}
        if not isinstance(item, dict):
            continue
        item_title = str(item.get("title") or "").strip()
        content = str(item.get("content") or "").strip()
        if not item_title and content:
            item_title = content[:40]
        if not item_title:
            continue
        items.append({"title": item_title[:80], "content": content[:2000]})
        if len(items) >= MAX_ITEMS:
            break
    return items


def normalize_outline(payload: dict, fallback_title: str) -> dict:
    title = str(payload.get("title") or fallback_title).strip() or fallback_title
    parts: list[dict] = []
    raw_parts = payload.get("parts")
    if isinstance(raw_parts, list):
        for index, part in enumerate(raw_parts, start=1):
            if not isinstance(part, dict):
                continue
            part_title = str(part.get("title") or "").strip() or f"第{index}部分"
            groups: list[dict] = []
            raw_groups = part.get("groups") if isinstance(part.get("groups"), list) else []
            for group in raw_groups:
                if isinstance(group, str):
                    group = {"title": group, "items": []}
                if not isinstance(group, dict):
                    continue
                group_title = str(group.get("title") or "").strip()
                items = _clean_items(group.get("items"))
                if not group_title or not items:
                    continue
                groups.append(
                    {
                        "title": group_title[:80],
                        "content": str(group.get("content") or "").strip()[:2000],
                        "items": items,
                    }
                )
                if len(groups) >= MAX_GROUPS:
                    break
            if groups:
                parts.append({"title": part_title[:80], "groups": groups})
            else:
                items = _clean_items(part.get("items"))
                if items:
                    parts.append({"title": part_title[:80], "items": items})
            if len(parts) >= MAX_PARTS:
                break
    if not parts:
        raise ValueError("模型没有返回可用的分段")
    return {"title": title[:80], "parts": parts}


def parse_outline_json(text: str, fallback_title: str) -> dict:
    candidate = (text or "").strip()
    if candidate.startswith("```"):
        candidate = candidate.removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    try:
        parsed = json.loads(candidate)
    except json.JSONDecodeError:
        start, end = candidate.find("{"), candidate.rfind("}")
        if start < 0 or end <= start:
            raise ValueError("模型没有返回分段 JSON") from None
        try:
            parsed = json.loads(candidate[start : end + 1])
        except json.JSONDecodeError as exc:
            raise ValueError("模型没有返回分段 JSON") from exc
    if not isinstance(parsed, dict):
        raise ValueError("模型没有返回分段 JSON")
    return normalize_outline(parsed, fallback_title)


def _response_text(response) -> str:
    content = getattr(response, "content", "")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        chunks: list[str] = []
        for block in content:
            if isinstance(block, str):
                chunks.append(block)
            elif isinstance(block, dict) and block.get("text"):
                chunks.append(str(block["text"]))
        return "".join(chunks)
    return str(content or "")


async def recognize_encyclopedia_document(filename: str, data: bytes) -> dict:
    source = extract_document_text(filename, data)
    if not source:
        raise ValueError("未能从文件中读取文字")
    clipped = source[:MAX_SOURCE_CHARS]
    fallback_title = filename.rsplit(".", 1)[0] if "." in filename else filename
    model = load_chat_model(
        fully_specified_name=ENCYCLOPEDIA_MODEL,
        temperature=0.2,
        extra_body={"thinking": {"type": "disabled"}},
    )
    response = await model.ainvoke(
        [
            SystemMessage(
                content=(
                    "你是鸿扬百科文档整理助手。把资料整理成固定分段，不要编造资料里没有的内容。"
                    "只输出一个 JSON 对象，格式为 "
                    '{"title":"文档名称","parts":[{"title":"第1部分:涂裱工材料",'
                    '"groups":[{"title":"瑞士西卡","content":"品牌产品优势",'
                    '"items":[{"title":"加固剂","content":"规格、材料说明和功能特点"}]}]}]}。'
                    "parts 是第一级，按原文顺序，标题写成「第N部分:名称」。"
                    "groups 是第二级品牌，例如瑞士西卡；items 是第三级品名，例如加固剂。"
                    "同一品牌下的品名放进同一个 group。品牌产品优势写入 group 的 content，"
                    "品名的规格、材料说明和功能特点写入 item 的 content，使用原文表述。"
                    "不要输出 JSON 以外的文字。"
                )
            ),
            HumanMessage(content=f"文档名称：{fallback_title}\n正文：\n{clipped}"),
        ]
    )
    return parse_outline_json(_response_text(response), fallback_title)


def outline_from_titled_sheets(title: str, sheets: list[dict]) -> dict:
    """PDF 只保留识别出的标题和对应图片，不带文字段落。"""
    cleaned = []
    for sheet in sheets:
        name = str(sheet.get("title") or "").strip()[:80]
        url = str(sheet.get("url") or "").strip()
        if not name or not url:
            continue
        cleaned.append({"title": name, "url": url})
    if not cleaned:
        raise ValueError("没有识别到红色标题，无法按标题拆成图片")
    return {"title": (str(title or "").strip() or "鸿扬百科")[:80], "parts": [], "sheets": cleaned}


def encyclopedia_gallery_outline(name: str, description: str) -> dict:
    title = str(name or "").strip()
    if not title:
        raise ValueError("请输入图库名称")
    if len(title) > 80:
        raise ValueError("图库名称不能超过 80 字")
    text = str(description or "").strip()
    if len(text) > 255:
        raise ValueError("说明不能超过 255 字")
    return {"title": title, "description": text, "images": []}


def _gallery_upload_error() -> str:
    return (
        "支持图片、视频、PDF、Excel、Word、PPT、CAD"
        "（png/jpg/webp、mp4/mov/webm、pdf、xls/xlsx、doc/docx、ppt/pptx、dwg/dxf）"
    )


def parse_gallery_upload(filename: str) -> tuple[str, str, str]:
    suffix = Path(filename or "").suffix.lower()
    meta = GALLERY_UPLOAD_TYPES.get(suffix)
    if meta is None:
        raise ValueError(_gallery_upload_error())
    kind, content_type = meta
    return kind, content_type, suffix


def gallery_image_content_type(filename: str) -> str:
    """兼容单测：仅图片扩展名。"""
    kind, content_type, _suffix = parse_gallery_upload(filename)
    if kind != "image":
        raise ValueError("仅支持 PNG、JPG、WebP")
    return content_type


def max_gallery_upload_bytes(kind: str) -> int:
    if kind == "video":
        return MAX_GALLERY_VIDEO_BYTES
    if kind == "image":
        return MAX_GALLERY_IMAGE_BYTES
    return MAX_GALLERY_DOC_BYTES


def gallery_storage_folder(kind: str) -> str:
    if kind == "image":
        return "images"
    if kind == "video":
        return "videos"
    return "files"


def append_gallery_image_refs(outline: dict, additions: list[dict]) -> dict:
    images = [item for item in (outline.get("images") or []) if isinstance(item, dict)]
    if not additions:
        raise ValueError("请选择要上传的文件")
    if len(images) + len(additions) > MAX_GALLERY_ITEMS:
        raise ValueError(f"一个图库最多 {MAX_GALLERY_ITEMS} 项素材")
    next_outline = dict(outline)
    next_outline["images"] = [*images, *additions]
    return next_outline


def _validate_gallery_external_url(url: str) -> str:
    text = str(url or "").strip()
    if not text.startswith(("http://", "https://")):
        raise ValueError("链接须以 http:// 或 https:// 开头")
    if len(text) > 2048:
        raise ValueError("链接过长")
    return text


async def create_encyclopedia_gallery(db: AsyncSession, user: User, name: str, description: str) -> dict:
    outline = encyclopedia_gallery_outline(name, description)
    repo = EncyclopediaFileRepository(db)
    existing = await repo.list_items()
    if any(item.file_type == "gallery" and item.name == outline["title"] for item in existing):
        raise ValueError("已有同名图库")
    item = await repo.create(
        {
            "id": str(uuid.uuid4()),
            "name": outline["title"],
            "file_type": "gallery",
            "source_name": "",
            "uploader": (user.username or "")[:80],
            "outline": outline,
            "created_by": str(user.uid),
        }
    )
    return {"file": item.to_dict()}


async def add_encyclopedia_gallery_images(
    db: AsyncSession,
    item_id: str,
    uploads: list[tuple[str, bytes]],
) -> dict:
    repo = EncyclopediaFileRepository(db)
    item = await repo.get(item_id)
    if item is None or item.file_type != "gallery":
        raise ValueError("图库不存在")
    prepared: list[tuple[str, bytes, str, str, str]] = []
    for filename, data in uploads:
        kind, content_type, suffix = parse_gallery_upload(filename)
        if not data:
            raise ValueError("文件内容为空")
        limit = max_gallery_upload_bytes(kind)
        if len(data) > limit:
            label = "视频" if kind == "video" else "图片" if kind == "image" else "文件"
            raise ValueError(f"单个{label}不能超过 {limit // (1024 * 1024)}MB")
        prepared.append((Path(filename).name, data, kind, content_type, suffix))
    default_names = {
        "image": "图片",
        "video": "视频",
        "pdf": "PDF",
        "word": "Word",
        "excel": "Excel",
        "ppt": "PPT",
        "cad": "CAD",
    }
    additions = [
        {
            "name": (filename[:80] or default_names.get(kind, "文件")),
            "url": "pending",
            "kind": kind,
        }
        for filename, _data, kind, _ctype, _suffix in prepared
    ]
    outline = append_gallery_image_refs(dict(item.outline or {}), additions)
    kept = outline["images"][: len(outline["images"]) - len(additions)]
    stored = []
    for filename, data, kind, content_type, suffix in prepared:
        folder = gallery_storage_folder(kind)
        object_name = f"encyclopedia/{item.id}/{folder}/{uuid.uuid4().hex}{suffix}"
        url = await store_encyclopedia_object(object_name, data, content_type=content_type)
        stored.append(
            {
                "name": filename[:80] or default_names.get(kind, "文件"),
                "url": url,
                "kind": kind,
            }
        )
    outline["images"] = [*kept, *stored]
    item.outline = outline
    flag_modified(item, "outline")
    await db.flush()
    payload = item.to_dict()
    payload["outline"] = await _resolve_outline_urls(payload.get("outline") or {})
    return {"file": payload}


async def add_encyclopedia_gallery_link(
    db: AsyncSession,
    item_id: str,
    *,
    url: str,
    name: str = "",
) -> dict:
    repo = EncyclopediaFileRepository(db)
    item = await repo.get(item_id)
    if item is None or item.file_type != "gallery":
        raise ValueError("图库不存在")
    normalized = _validate_gallery_external_url(url)
    display = str(name or "").strip() or normalized[:80]
    if len(display) > 80:
        display = display[:80]
    addition = {"name": display, "url": normalized, "kind": "link"}
    outline = append_gallery_image_refs(dict(item.outline or {}), [addition])
    item.outline = outline
    flag_modified(item, "outline")
    await db.flush()
    payload = item.to_dict()
    payload["outline"] = await _resolve_outline_urls(payload.get("outline") or {})
    return {"file": payload}


async def list_encyclopedia_files(db: AsyncSession) -> dict:
    items = await EncyclopediaFileRepository(db).list_items()
    files = []
    for item in items:
        payload = item.to_dict()
        payload["outline"] = await _resolve_outline_urls(payload.get("outline") or {})
        files.append(payload)
    return {"files": files}


async def save_recognized_encyclopedia_file(
    db: AsyncSession,
    user: User,
    *,
    name: str,
    file_type: str,
    filename: str,
    data: bytes,
) -> dict:
    display_name = str(name or "").strip()
    if not display_name:
        raise ValueError("请输入文件名称")
    if len(display_name) > 200:
        raise ValueError("文件名称不能超过 200 字")
    source_name = filename or display_name
    file_id = str(uuid.uuid4())
    lower_name = source_name.lower()
    if lower_name.endswith(".pdf") or lower_name.endswith((".ppt", ".pptx")):
        rendered = split_pdf_document(data) if lower_name.endswith(".pdf") else split_presentation_by_title(source_name, data)
        if not rendered:
            raise ValueError("没有可拆分的页面")
        sheets = []
        for index, sheet in enumerate(rendered, start=1):
            object_name = f"encyclopedia/{file_id}/{index}.png"
            url = await store_encyclopedia_object(object_name, sheet["data"], content_type="image/png")
            sheets.append({"title": sheet["title"], "url": url})
        outline = outline_from_titled_sheets(display_name, sheets)
    else:
        outline = await recognize_encyclopedia_document(source_name, data)
    item = await EncyclopediaFileRepository(db).create(
        {
            "id": file_id,
            "name": display_name,
            "file_type": (file_type or "word").strip()[:32] or "word",
            "source_name": (filename or display_name)[:255],
            "uploader": (user.username or "")[:80],
            "outline": outline,
            "created_by": str(user.uid),
        }
    )
    return {"file": item.to_dict()}


async def delete_encyclopedia_file(db: AsyncSession, item_id: str) -> dict:
    repo = EncyclopediaFileRepository(db)
    item = await repo.get(item_id)
    if item is None:
        raise ValueError("文件不存在")
    await delete_encyclopedia_prefix(item.id)
    await repo.delete(item)
    return {"ok": True}


def _shareable_public_path(url: str) -> str:
    return str(url or "").strip().split("?", 1)[0].split("#", 1)[0]


def _is_shareable_encyclopedia_asset(url: str, suffixes: tuple[str, ...]) -> bool:
    path = _shareable_public_path(url)
    if ".." in path or not path.lower().endswith(suffixes):
        return False
    if path.startswith("/public/encyclopedia/"):
        return True
    if path.startswith("/public/images/") and suffixes[0].startswith("."):
        # 历史百科图片可能落在 /public/images/
        return suffixes[0] in (".png", ".jpg", ".jpeg", ".webp")
    if path.startswith("https://") and "/encyclopedia/" in path:
        return True
    return False


def _is_shareable_unit_gallery_asset(url: str, suffixes: tuple[str, ...]) -> bool:
    path = _shareable_public_path(url)
    if ".." in path or not path.lower().endswith(suffixes):
        return False
    prefixes = (
        "/public/images/estate-unit-gallery/",
        "/public/videos/estate-unit-gallery/",
        "/public/files/estate-unit-gallery/",
    )
    if any(path.startswith(prefix) for prefix in prefixes):
        return True
    if path.startswith(("https://", "http://")) and "estate-unit-gallery" in path:
        return True
    # 旧版户型图库：MinIO /public/images/{uid}/、/public/images/mp_* 等（与 Nginx 同源）
    if path.startswith("/public/images/") and path.lower().endswith(suffixes):
        if "/encyclopedia/" in path or path.startswith("/public/images/admin/"):
            return False
        return True
    if path.startswith("/public/videos/") and path.lower().endswith(suffixes):
        if "/encyclopedia/" in path:
            return False
        return True
    return False


def _is_shareable_estate_plan_asset(url: str, suffixes: tuple[str, ...]) -> bool:
    path = _shareable_public_path(url)
    if ".." in path or not path.lower().endswith(suffixes):
        return False
    if path.startswith("/public/estate-plans/"):
        return True
    if path.startswith("https://") and "estate-plans" in path:
        return True
    return False


def _is_shareable_public_image_url(url: str) -> bool:
    suffixes = (".png", ".jpg", ".jpeg", ".webp", ".gif")
    return (
        _is_shareable_encyclopedia_asset(url, suffixes)
        or _is_shareable_unit_gallery_asset(url, suffixes)
        or _is_shareable_estate_plan_asset(url, suffixes)
    )


def _is_shareable_public_video_url(url: str) -> bool:
    suffixes = (".mp4", ".mov", ".webm", ".m4v")
    return (
        _is_shareable_encyclopedia_asset(url, suffixes)
        or _is_shareable_unit_gallery_asset(url, suffixes)
        or _is_shareable_estate_plan_asset(url, suffixes)
    )


def _is_shareable_public_pdf_url(url: str) -> bool:
    return (
        _is_shareable_encyclopedia_asset(url, (".pdf",))
        or _is_shareable_unit_gallery_asset(url, (".pdf",))
        or _is_shareable_estate_plan_asset(url, (".pdf",))
    )


def _normalize_sheet_kind(url: str, raw_kind: object | None) -> str:
    kind = str(raw_kind or "").strip().lower()
    if kind in ("image", "video", "pdf", "link"):
        return kind
    if _is_shareable_public_video_url(url):
        return "video"
    if _is_shareable_public_pdf_url(url):
        return "pdf"
    if _is_shareable_public_image_url(url):
        return "image"
    return "link"


def _is_shareable_sheet_url(url: str) -> bool:
    if _is_shareable_public_image_url(url):
        return True
    if _is_shareable_public_video_url(url):
        return True
    if _is_shareable_public_pdf_url(url):
        return True
    path = _shareable_public_path(url)
    if ".." in path:
        return False
    if path.startswith("/public/estate-plans/"):
        return True
    return path.lower().startswith(("http://", "https://"))


def _clean_sheets(raw_sheets) -> list[dict]:
    sheets: list[dict] = []
    if not isinstance(raw_sheets, list):
        return sheets
    for sheet in raw_sheets:
        if not isinstance(sheet, dict):
            continue
        url = str(sheet.get("url") or "").strip().split("?", 1)[0].split("#", 1)[0]
        kind = _normalize_sheet_kind(url, sheet.get("kind"))
        if kind == "image" and not _is_shareable_public_image_url(url):
            continue
        if kind == "video" and not _is_shareable_public_video_url(url):
            continue
        if kind == "pdf" and not _is_shareable_public_pdf_url(url):
            continue
        if kind == "link" and not _is_shareable_sheet_url(url):
            continue
        default_titles = {"image": "材料图片", "video": "材料视频", "pdf": "PDF 文档", "link": "链接"}
        title = str(sheet.get("title") or "").strip()[:80] or default_titles[kind]
        sheets.append({"title": title, "url": url[:300], "kind": kind})
        if len(sheets) >= 50:
            break
    return sheets


_EARLY_PLAN_PART_TITLE = "前期产品"
_FILE_LINE_RE = re.compile(r"^文件：(.+)$")


def _parse_early_stage_plan_share_parts(parts: list) -> tuple[str, list[str]]:
    estate = ""
    labels: list[str] = []
    for part in parts or []:
        if not isinstance(part, dict):
            continue
        if str(part.get("title") or "").strip() != _EARLY_PLAN_PART_TITLE:
            continue
        for item in part.get("items") or []:
            if not isinstance(item, dict):
                continue
            for line in str(item.get("content") or "").splitlines():
                line = line.strip()
                if line.startswith("楼盘："):
                    estate = line.removeprefix("楼盘：").strip()
                match = _FILE_LINE_RE.match(line)
                if match:
                    labels.append(match.group(1).strip())
    return estate, labels


def _plan_display_label(plan: dict) -> str:
    remark = str(plan.get("remark") or "").strip()
    if remark:
        return remark if len(remark) <= 24 else f"{remark[:24]}…"
    file_name = str(plan.get("fileName") or "").strip()
    if not file_name or file_name.lower().startswith("tmp_"):
        product = str(plan.get("productType") or "").strip()
        return product or "前期产品"
    stem = re.sub(r"\.[^.]+$", "", file_name)
    return stem or "前期产品"


def _plan_file_entries(plan: dict) -> list[dict]:
    entries: list[dict] = []
    for row in plan.get("files") or []:
        if isinstance(row, dict) and str(row.get("url") or "").strip():
            entries.append(row)
    if not entries:
        url = str(plan.get("fileUrl") or "").strip()
        if url:
            entries.append({"name": plan.get("fileName") or "文件", "url": url, "kind": ""})
    return entries


def _plan_labels_for_match(plan: dict) -> set[str]:
    labels = {_plan_display_label(plan)}
    product = str(plan.get("productType") or "").strip()
    if product:
        labels.add(product)
    remark = str(plan.get("remark") or "").strip()
    if remark:
        labels.add(remark)
        if len(remark) > 24:
            labels.add(f"{remark[:24]}…")
    return {label for label in labels if label}


def _sheet_rows_from_plan(plan: dict) -> list[dict]:
    rows: list[dict] = []
    title = _plan_display_label(plan)
    for file in _plan_file_entries(plan):
        url = str(file.get("url") or "").strip().split("?", 1)[0].split("#", 1)[0]
        if not url:
            continue
        kind = _normalize_sheet_kind(url, file.get("kind"))
        rows.append({"title": title, "url": url, "kind": kind})
    return rows


def sheets_from_bundle_plans(plan_rows: list, estate: str, labels: list[str]) -> list[dict]:
    """按楼盘名与 parts 内「文件：」行，从 bundle plans 生成分享 sheets（单测用）。"""
    candidates = [
        row for row in plan_rows if isinstance(row, dict) and str(row.get("estate") or "").strip() == estate
    ]
    if not candidates:
        return []
    sheets: list[dict] = []
    seen_urls: set[str] = set()
    wanted = [label for label in labels if label]

    def append_plan(plan: dict) -> None:
        for row in _sheet_rows_from_plan(plan):
            url = row["url"]
            if url in seen_urls:
                continue
            seen_urls.add(url)
            sheets.append(row)

    if wanted:
        for label in wanted:
            for plan in candidates:
                if label not in _plan_labels_for_match(plan):
                    continue
                append_plan(plan)
                break
    else:
        for plan in candidates:
            append_plan(plan)
    return sheets


async def _hydrate_early_stage_plan_sheets(
    db: AsyncSession, parts: list, sheets: list | None
) -> list | None:
    incoming = sheets if isinstance(sheets, list) else []
    if _clean_sheets(incoming):
        return incoming
    estate, labels = _parse_early_stage_plan_share_parts(parts)
    if not estate:
        return incoming
    data = await get_admin_platform_bundle(db)
    bundle = data.get("bundle") if isinstance(data.get("bundle"), dict) else {}
    plan_rows = bundle.get("plans") if isinstance(bundle.get("plans"), list) else []
    built = sheets_from_bundle_plans(plan_rows, estate, labels)
    return built if built else incoming


def prepare_share_outline(title: str, parts: list, sheets: list | None = None) -> dict:
    fallback = str(title or "").strip() or "鸿扬百科"
    cleaned_sheets = _clean_sheets(sheets)
    try:
        outline = normalize_outline({"title": fallback, "parts": parts}, fallback)
    except ValueError as exc:
        if not cleaned_sheets:
            raise ValueError("请选择要分享的条目") from exc
        outline = {"title": fallback[:80], "parts": []}
    if cleaned_sheets:
        outline["sheets"] = cleaned_sheets
    return outline


async def _user_for_encyclopedia_share_creator(db: AsyncSession, created_by: str | None) -> User | None:
    uid = str(created_by or "").strip()
    if not uid:
        return None
    return await UserRepository().get_by_uid_with_db(db, uid)


async def sharer_contact(db: AsyncSession, user: User) -> dict:
    phone = (user.phone_number or "").strip()
    repo = EmployeeRepository(db)
    employee = await repo.get_by_login_account(phone) if phone else None
    if employee is None and (user.username or "").strip():
        employee = await repo.get_by_login_account(user.username.strip())
    role = str(employee.role if employee and employee.role else "").strip() or "家装顾问"
    return {
        "name": ((employee.name if employee else "") or (user.username or ""))[:80],
        "role": role[:64],
        "branch": ((employee.current_branch if employee else "") or (employee.current_department if employee else "") or "")[:80],
        "phone": ((employee.login_account if employee else "") or phone)[:32],
    }


async def create_encyclopedia_share(
    db: AsyncSession, user: User, title: str, parts: list, sheets: list | None = None
) -> dict:
    sheets = await _hydrate_early_stage_plan_sheets(db, parts, sheets)
    outline = prepare_share_outline(title, parts, sheets)
    outline["sharer"] = await sharer_contact(db, user)
    item = await EncyclopediaShareRepository(db).create(
        {
            "id": str(uuid.uuid4()),
            "title": outline["title"],
            "outline": outline,
            "created_by": str(user.uid or ""),
        }
    )
    return {"share": item.to_public_dict()}


async def get_encyclopedia_share(db: AsyncSession, share_id: str) -> dict:
    item = await EncyclopediaShareRepository(db).get(share_id)
    if item is None:
        raise ValueError("分享不存在或已失效")
    # 始终以 DB outline 为准；测试机旧版 to_public_dict 只返回嵌套 outline，顶层 sheets 为空会导致 H5 白屏。
    outline = item.outline if isinstance(item.outline, dict) else {}
    sharer = outline.get("sharer") if isinstance(outline.get("sharer"), dict) else {}
    if not str(sharer.get("name") or "").strip() and not str(sharer.get("phone") or "").strip():
        creator = await _user_for_encyclopedia_share_creator(db, item.created_by)
        if creator is not None:
            sharer = await sharer_contact(db, creator)
    parts = outline.get("parts") if isinstance(outline.get("parts"), list) else []
    sheets = outline.get("sheets") if isinstance(outline.get("sheets"), list) else []
    if not sheets:
        hydrated = await _hydrate_early_stage_plan_sheets(db, parts, sheets)
        cleaned = _clean_sheets(hydrated)
        if cleaned:
            sheets = cleaned
    data = {
        "id": item.id,
        "title": str(outline.get("title") or item.title or "鸿扬百科")[:80],
        "parts": parts,
        "sheets": sheets,
        "sharer": {
            "name": str(sharer.get("name") or "")[:80],
            "role": str(sharer.get("role") or "")[:64],
            "branch": str(sharer.get("branch") or "")[:80],
            "phone": str(sharer.get("phone") or "")[:32],
        },
    }
    resolved = await _resolve_outline_urls(
        {"title": data["title"], "parts": data["parts"], "sheets": data["sheets"]}
    )
    data["parts"] = resolved.get("parts") or data["parts"] or []
    data["sheets"] = resolved.get("sheets") if isinstance(resolved.get("sheets"), list) else data["sheets"] or []
    return data


def _share_item_html(item: dict) -> str:
    content = html.escape(str(item.get("content") or "该条目没有正文"))
    return (
        "<article class=\"item\">"
        f"<h4>{html.escape(str(item.get('title') or ''))}</h4>"
        f"<p>{content}</p>"
        "</article>"
    )


def _share_sheets_html(sheets) -> str:
    blocks = []
    for sheet in sheets or []:
        if not isinstance(sheet, dict):
            continue
        url = str(sheet.get("url") or "").strip()
        if not _is_shareable_sheet_url(url):
            continue
        kind = _normalize_sheet_kind(url, sheet.get("kind"))
        title = html.escape(str(sheet.get("title") or "材料图片"))
        src = html.escape(url, quote=True)
        if kind == "image" and _is_shareable_public_image_url(url):
            blocks.append(f'<figure class="sheet"><img src="{src}" alt="{title}"><figcaption>{title}</figcaption></figure>')
        elif kind == "video" and _is_shareable_public_video_url(url):
            blocks.append(
                f'<figure class="sheet"><video controls playsinline preload="metadata" src="{src}"></video>'
                f"<figcaption>{title}</figcaption></figure>"
            )
        elif kind == "pdf" and _is_shareable_public_pdf_url(url):
            blocks.append(
                f'<figure class="sheet sheet-pdf"><iframe src="{src}" title="{title}"></iframe>'
                f'<figcaption>{title}</figcaption>'
                f'<p class="sheet-pdf-open"><a href="{src}" rel="noopener noreferrer" target="_blank">打开 PDF</a></p></figure>'
            )
        else:
            blocks.append(f'<p class="sheet-link"><a href="{src}" rel="noopener noreferrer" target="_blank">{title}</a></p>')
    return "".join(blocks)


def render_encyclopedia_share_page(share: dict) -> str:
    sections = []
    for part in share.get("parts") or []:
        groups = part.get("groups") if isinstance(part.get("groups"), list) else []
        if groups:
            blocks = []
            for group in groups:
                if not isinstance(group, dict):
                    continue
                advantage = str(group.get("content") or "").strip()
                advantage_html = f"<p class=\"advantage\">{html.escape(advantage)}</p>" if advantage else ""
                items = "".join(_share_item_html(item) for item in group.get("items") or [] if isinstance(item, dict))
                blocks.append(
                    "<section class=\"group\">"
                    f"<h3>{html.escape(str(group.get('title') or ''))}</h3>"
                    f"{advantage_html}{items}"
                    "</section>"
                )
            body = "".join(blocks)
        else:
            body = "".join(_share_item_html(item) for item in part.get("items") or [] if isinstance(item, dict))
        sections.append(
            "<section class=\"part\">"
            f"<h2>{html.escape(str(part.get('title') or ''))}</h2>"
            f"{body}"
            "</section>"
        )
    title = html.escape(str(share.get("title") or "鸿扬百科"))
    footer = _sharer_footer(share.get("sharer") if isinstance(share.get("sharer"), dict) else {})
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{title}</title>
  <style>
    body {{ margin: 0; background: #f6f7f9; color: #1f2329; font-family: -apple-system, "PingFang SC", "Microsoft YaHei", sans-serif; }}
    main {{ max-width: 480px; min-height: 100vh; margin: 0 auto; background: #fff; }}
    header {{ padding: 28px 20px 12px; }}
    .brand {{ margin: 0 0 8px; color: #3370ff; font-size: 13px; }}
    h1 {{ margin: 0; font-size: 22px; line-height: 1.4; }}
    .part {{ border-top: 8px solid #f6f7f9; }}
    h2 {{ margin: 0; padding: 14px 16px; font-size: 16px; }}
    .group {{ border-top: 1px solid #f0f1f3; }}
    h3 {{ margin: 0; padding: 14px 16px 6px; font-size: 15px; }}
    .item {{ padding: 12px 16px 12px 32px; border-top: 1px solid #f0f1f3; }}
    h4 {{ margin: 0 0 8px; font-size: 15px; }}
    p {{ margin: 0; color: #4e5969; font-size: 14px; line-height: 1.7; white-space: pre-wrap; }}
    p.advantage {{ padding: 0 16px 10px; font-size: 13px; }}
    figure.sheet {{ margin: 0; border-top: 8px solid #f6f7f9; }}
    figure.sheet img,
    figure.sheet video {{ display: block; width: 100%; }}
    figure.sheet.sheet-pdf iframe {{ display: block; width: 100%; height: min(72vh, 640px); border: 0; background: #f6f7f9; }}
    figure.sheet figcaption {{ padding: 10px 16px 14px; color: #4e5969; font-size: 13px; }}
    p.sheet-pdf-open {{ padding: 0 16px 14px; font-size: 14px; }}
    p.sheet-pdf-open a {{ color: #3370ff; }}
    p.sheet-link {{ padding: 16px; font-size: 15px; }}
    p.sheet-link a {{ color: #3370ff; word-break: break-all; }}
    .sharer {{ border-top: 8px solid #f6f7f9; }}
    .row {{ display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 16px; font-size: 16px; }}
    .row + .row {{ border-top: 1px solid #f0f1f3; }}
    .phone {{ display: inline-flex; align-items: center; gap: 6px; color: #3370ff; text-decoration: none; }}
    .phone em {{ padding: 2px 10px; border: 1px solid #3370ff; border-radius: 14px; font-style: normal; font-size: 13px; }}
  </style>
</head>
<body>
  <main>
    <header>
      <p class="brand">鸿扬百科</p>
      <h1>{title}</h1>
    </header>
    {_share_sheets_html(share.get("sheets"))}
    {''.join(sections)}
    {footer}
  </main>
</body>
</html>"""


def _sharer_footer(sharer: dict) -> str:
    name = str(sharer.get("name") or "").strip()
    role = str(sharer.get("role") or "").strip() or "分享人"
    phone = str(sharer.get("phone") or "").strip()
    if not name and not phone:
        return ""
    rows = (
        "<div class=\"row\">"
        f"<span>{html.escape(role)}</span><strong>{html.escape(name)}</strong>"
        "</div>"
    )
    if phone:
        tel = "".join(ch for ch in phone if ch.isdigit() or ch == "+")
        rows += (
            "<div class=\"row\"><span>联系方式</span>"
            f"<a class=\"phone\" href=\"tel:{html.escape(tel)}\">"
            "<svg width=\"16\" height=\"16\" viewBox=\"0 0 24 24\" fill=\"none\" stroke=\"currentColor\" stroke-width=\"2\" aria-hidden=\"true\"><path d=\"M22 16.9v3a2 2 0 0 1-2.2 2 19.8 19.8 0 0 1-8.6-3.1 19.5 19.5 0 0 1-6-6A19.8 19.8 0 0 1 2.1 4.2 2 2 0 0 1 4.1 2h3a2 2 0 0 1 2 1.7c.1.9.3 1.8.6 2.6a2 2 0 0 1-.5 2.1L8.1 9.9a16 16 0 0 0 6 6l1.5-1.1a2 2 0 0 1 2.1-.5c.8.3 1.7.5 2.6.6a2 2 0 0 1 1.7 2z\"/></svg>"
            f"<b>{html.escape(phone)}</b><em>拨打</em></a></div>"
        )
    return f"<footer class=\"sharer\">{rows}</footer>"


def render_encyclopedia_missing_page(message: str) -> str:
    text = html.escape(message or "分享不存在或已失效")
    return f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>分享无效</title></head>
<body style="font-family:sans-serif;padding:48px 20px;text-align:center;color:#646a73">{text}</body></html>"""
