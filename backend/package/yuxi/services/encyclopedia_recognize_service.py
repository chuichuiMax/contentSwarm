"""把鸿扬百科上传的文档整理成固定分段。"""

from __future__ import annotations

import html
import io
import json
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
from yuxi.repositories.encyclopedia_file_repository import EncyclopediaFileRepository, EncyclopediaShareRepository
from yuxi.storage.minio.client import aupload_file_to_minio, get_minio_client
from yuxi.storage.postgres.models_business import User

ENCYCLOPEDIA_MODEL = "deepseek:deepseek-flash"
MAX_SOURCE_CHARS = 16000
MAX_PARTS = 40
MAX_GROUPS = 30
MAX_ITEMS = 30
MAX_GALLERY_IMAGES = 50
MAX_GALLERY_IMAGE_BYTES = 100 * 1024 * 1024
GALLERY_IMAGE_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}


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


def gallery_image_content_type(filename: str) -> str:
    content_type = GALLERY_IMAGE_TYPES.get(Path(filename or "").suffix.lower())
    if content_type is None:
        raise ValueError("仅支持 PNG、JPG、WebP")
    return content_type


def append_gallery_image_refs(outline: dict, additions: list[dict]) -> dict:
    images = [item for item in (outline.get("images") or []) if isinstance(item, dict)]
    if not additions:
        raise ValueError("请选择图片")
    if len(images) + len(additions) > MAX_GALLERY_IMAGES:
        raise ValueError("一个图库最多 50 张图片")
    next_outline = dict(outline)
    next_outline["images"] = [*images, *additions]
    return next_outline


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
    prepared = []
    for filename, data in uploads:
        content_type = gallery_image_content_type(filename)
        if not data:
            raise ValueError("图片内容为空")
        if len(data) > MAX_GALLERY_IMAGE_BYTES:
            raise ValueError("单张图片不能超过 100MB")
        prepared.append((Path(filename).name, data, content_type, Path(filename).suffix.lower()))
    additions = [{"name": filename[:80] or "图片", "url": "pending"} for filename, *_rest in prepared]
    outline = append_gallery_image_refs(dict(item.outline or {}), additions)
    kept = outline["images"][: len(outline["images"]) - len(additions)]
    stored = []
    for filename, data, content_type, suffix in prepared:
        object_name = f"encyclopedia/{item.id}/images/{uuid.uuid4().hex}{suffix}"
        await get_minio_client().aupload_file("public", object_name, data, content_type=content_type)
        stored.append({"name": filename[:80] or "图片", "url": f"/public/{object_name}"})
    outline["images"] = [*kept, *stored]
    item.outline = outline
    flag_modified(item, "outline")
    await db.flush()
    return {"file": item.to_dict()}


async def list_encyclopedia_files(db: AsyncSession) -> dict:
    items = await EncyclopediaFileRepository(db).list_items()
    return {"files": [item.to_dict() for item in items]}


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
            await get_minio_client().aupload_file("public", object_name, sheet["data"], content_type="image/png")
            sheets.append({"title": sheet["title"], "url": f"/public/{object_name}"})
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
    await get_minio_client().adelete_objects_by_prefix("public", f"encyclopedia/{item.id}/")
    await repo.delete(item)
    return {"ok": True}


def _is_shareable_public_image_url(url: str) -> bool:
    path = str(url or "").strip().split("?", 1)[0].split("#", 1)[0]
    if not path.startswith("/public/") or ".." in path:
        return False
    return path.lower().endswith((".png", ".jpg", ".jpeg", ".webp"))


_MP_COVER_FILE_RE = re.compile(r"^/api/mp/content/covers/([0-9a-f-]{36})/file$", re.IGNORECASE)


def _public_path_from_media_url(url: str) -> str:
    path = str(url or "").strip().split("?", 1)[0].split("#", 1)[0]
    if _is_shareable_public_image_url(path):
        return path
    if path.startswith("http"):
        try:
            candidate = urlparse(path).path
        except ValueError:
            return ""
        if _is_shareable_public_image_url(candidate):
            return candidate
    return ""


def _ext_from_filename(name: str, content_type: str) -> str:
    lowered = str(name or "").lower()
    for ext in (".jpeg", ".jpg", ".png", ".webp"):
        if lowered.endswith(ext):
            return ext.lstrip(".")
    mime = str(content_type or "").lower()
    if "png" in mime:
        return "png"
    if "webp" in mime:
        return "webp"
    return "jpg"


async def _resolve_share_sheet_url(db: AsyncSession, user: User, url: str) -> str:
    public = _public_path_from_media_url(url)
    if public:
        return public
    path = str(url or "").strip().split("?", 1)[0].split("#", 1)[0]
    match = _MP_COVER_FILE_RE.match(path)
    if not match:
        return ""
    from yuxi.services.content_cover_service import get_cover_asset_file

    data, content_type, file_name = await get_cover_asset_file(db, user, match.group(1))
    ext = _ext_from_filename(file_name, content_type)
    object_name = f"encyclopedia/unit-gallery/{uuid.uuid4().hex}.{ext}"
    uploaded = await aupload_file_to_minio("public", object_name, data)
    return _public_path_from_media_url(uploaded)


async def _resolve_share_sheets(db: AsyncSession, user: User, raw_sheets) -> list[dict]:
    sheets: list[dict] = []
    if not isinstance(raw_sheets, list):
        return sheets
    for sheet in raw_sheets:
        if not isinstance(sheet, dict):
            continue
        resolved_url = await _resolve_share_sheet_url(db, user, str(sheet.get("url") or ""))
        if not resolved_url:
            continue
        entry = dict(sheet)
        entry["url"] = resolved_url
        sheets.append(entry)
    return sheets


async def _resolve_share_sheet_groups(db: AsyncSession, user: User, raw_groups) -> list[dict]:
    groups: list[dict] = []
    if not isinstance(raw_groups, list):
        return groups
    for raw in raw_groups:
        if not isinstance(raw, dict):
            continue
        label = str(raw.get("label") or "").strip()
        sheets = await _resolve_share_sheets(db, user, raw.get("sheets"))
        if label and sheets:
            groups.append({"label": label, "sheets": sheets})
    return groups


def _clean_sheets(raw_sheets, *, material_type: str = "") -> list[dict]:
    sheets: list[dict] = []
    if not isinstance(raw_sheets, list):
        return sheets
    default_type = str(material_type or "").strip()[:32]
    for sheet in raw_sheets:
        if not isinstance(sheet, dict):
            continue
        title = str(sheet.get("title") or "").strip()[:80] or "材料图片"
        url = str(sheet.get("url") or "").strip().split("?", 1)[0].split("#", 1)[0]
        if not _is_shareable_public_image_url(url):
            continue
        entry: dict = {"title": title, "url": url[:300]}
        sheet_type = str(sheet.get("material_type") or default_type or "").strip()[:32]
        if sheet_type:
            entry["material_type"] = sheet_type
        sheets.append(entry)
        if len(sheets) >= 50:
            break
    return sheets


def _clean_sheet_groups(raw_groups) -> list[dict]:
    groups: list[dict] = []
    if not isinstance(raw_groups, list):
        return groups
    for raw in raw_groups:
        if not isinstance(raw, dict):
            continue
        label = str(raw.get("label") or "").strip()[:32]
        sheets = _clean_sheets(raw.get("sheets"), material_type=label)
        if label and sheets:
            groups.append({"label": label, "sheets": sheets})
    return groups


def _clean_unit_gallery(raw) -> dict | None:
    if not isinstance(raw, dict):
        return None
    building_name = str(raw.get("building_name") or "").strip()[:80]
    folder_name = str(raw.get("folder_name") or "").strip()[:80]
    area = str(raw.get("area") or "").strip()[:32]
    layout = str(raw.get("layout") or "").strip()[:80]
    hero_caption = str(raw.get("hero_caption") or "").strip()[:120]
    if not building_name and not folder_name and not area:
        return None
    payload = {
        "building_name": building_name,
        "folder_name": folder_name,
        "area": area,
        "layout": layout,
    }
    if hero_caption:
        payload["hero_caption"] = hero_caption
    return payload


def prepare_share_outline(
    title: str,
    parts: list,
    sheets: list | None = None,
    *,
    sheet_groups: list | None = None,
    unit_gallery: dict | None = None,
) -> dict:
    fallback = str(title or "").strip() or "鸿扬百科"
    cleaned_groups = _clean_sheet_groups(sheet_groups)
    cleaned_sheets = _clean_sheets(sheets)
    if cleaned_groups:
        cleaned_sheets = [sheet for group in cleaned_groups for sheet in group["sheets"]]
    try:
        outline = normalize_outline({"title": fallback, "parts": parts}, fallback)
    except ValueError as exc:
        if not cleaned_sheets:
            raise ValueError("请选择要分享的条目") from exc
        outline = {"title": fallback[:80], "parts": []}
    if cleaned_sheets:
        outline["sheets"] = cleaned_sheets
    if cleaned_groups:
        outline["sheet_groups"] = cleaned_groups
    unit_payload = _clean_unit_gallery(unit_gallery)
    if unit_payload:
        outline["unit_gallery"] = unit_payload
        outline["share_kind"] = "unit_gallery"
    return outline


async def sharer_contact(db: AsyncSession, user: User) -> dict:
    phone = (user.phone_number or "").strip()
    repo = EmployeeRepository(db)
    employee = await repo.get_by_login_account(phone) if phone else None
    if employee is None and (user.username or "").strip():
        employee = await repo.get_by_login_account(user.username.strip())
    return {
        "name": ((employee.name if employee else "") or (user.username or ""))[:80],
        "role": (employee.role if employee else "")[:64],
        "phone": ((employee.login_account if employee else "") or phone)[:32],
    }


async def create_encyclopedia_share(
    db: AsyncSession,
    user: User,
    title: str,
    parts: list,
    sheets: list | None = None,
    *,
    sheet_groups: list | None = None,
    unit_gallery: dict | None = None,
    hide_brand: bool = False,
) -> dict:
    resolved_groups = await _resolve_share_sheet_groups(db, user, sheet_groups)
    resolved_sheets = await _resolve_share_sheets(db, user, sheets)
    outline = prepare_share_outline(
        title,
        parts,
        resolved_sheets,
        sheet_groups=resolved_groups,
        unit_gallery=unit_gallery,
    )
    if hide_brand:
        outline["hide_brand"] = True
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
    return item.to_public_dict()


def _share_item_html(item: dict) -> str:
    content = html.escape(str(item.get("content") or "该条目没有正文"))
    return (
        "<article class=\"item\">"
        f"<h4>{html.escape(str(item.get('title') or ''))}</h4>"
        f"<p>{content}</p>"
        "</article>"
    )


def _share_sheet_figure(
    sheet: dict,
    *,
    group_label: str = "",
    with_type_heading: bool = False,
) -> str:
    if not isinstance(sheet, dict):
        return ""
    url = str(sheet.get("url") or "")
    if not _is_shareable_public_image_url(url):
        return ""
    title = str(sheet.get("title") or "材料图片")
    material_type = str(sheet.get("material_type") or group_label or "").strip()
    caption = material_type or title
    if material_type and title and title not in {material_type, "材料图片", "图片"}:
        caption = f"{material_type} · {title}"
    alt = html.escape(material_type or title)
    src = html.escape(url, quote=True)
    cap = html.escape(caption)
    heading = ""
    if with_type_heading and material_type:
        heading = f'<p class="unit-type-above">{html.escape(material_type)}</p>'
    figcaption = "" if with_type_heading else f"<figcaption>{cap}</figcaption>"
    figure_class = "sheet unit-sheet" if with_type_heading else "sheet"
    return (
        f'<figure class="{figure_class}">'
        f'{heading}<img class="share-preview-img" src="{src}" alt="{alt}">{figcaption}'
        "</figure>"
    )


_SHARE_IMAGE_PREVIEW_ASSETS = """
    figure.sheet img.share-preview-img,
    .unit-group img.share-preview-img { cursor: zoom-in; }
    .image-tap-preview {
      position: fixed; inset: 0; z-index: 2000;
      display: flex; flex-direction: column; align-items: center; justify-content: center;
      gap: 16px; padding: 24px 16px 32px;
      background: rgb(0 0 0 / 88%); cursor: zoom-out;
    }
    .image-tap-preview img {
      max-width: min(100%, 920px); max-height: min(72vh, 720px);
      width: auto; height: auto; object-fit: contain;
      border-radius: 4px; background: #fff; cursor: default;
    }
    .image-tap-preview .hint {
      margin: 0; padding: 8px 18px; border-radius: 999px;
      background: rgb(255 255 255 / 14%); color: rgb(255 255 255 / 92%);
      font-size: 14px; line-height: 1.4; user-select: none;
    }
"""

_SHARE_IMAGE_PREVIEW_SCRIPT = """
<script>
(function () {
  var overlay = null;
  function onKey(e) { if (e.key === "Escape") close(); }
  function close() {
    if (!overlay) return;
    overlay.remove();
    overlay = null;
    document.removeEventListener("keydown", onKey);
  }
  function openPreview(src, alt) {
    close();
    overlay = document.createElement("div");
    overlay.className = "image-tap-preview";
    overlay.setAttribute("role", "dialog");
    overlay.setAttribute("aria-modal", "true");
    var img = document.createElement("img");
    img.src = src;
    img.alt = alt || "预览图";
    img.addEventListener("click", function (e) { e.stopPropagation(); });
    var hint = document.createElement("p");
    hint.className = "hint";
    hint.textContent = "点击任意处关闭";
    overlay.appendChild(img);
    overlay.appendChild(hint);
    overlay.addEventListener("click", close);
    document.body.appendChild(overlay);
    document.addEventListener("keydown", onKey);
  }
  function bindPreview(el) {
    el.addEventListener("click", function () {
      var img = el.tagName === "IMG" ? el : el.querySelector("img.share-preview-img");
      var src = el.getAttribute("data-preview-src") || (img && img.getAttribute("src")) || "";
      var alt = el.getAttribute("data-preview-alt") || (img && img.getAttribute("alt")) || "";
      if (src) openPreview(src, alt);
    });
  }
  document.querySelectorAll("img.share-preview-img").forEach(bindPreview);
  document.querySelectorAll(".unit-hero[data-preview-src]").forEach(bindPreview);
})();
</script>
"""


def _share_sheets_html(sheets) -> str:
    return "".join(_share_sheet_figure(sheet) for sheet in sheets or [])


def _pick_hero_sheet(sheet_groups: list, sheets: list | None) -> dict | None:
    for group in sheet_groups or []:
        if not isinstance(group, dict):
            continue
        if group.get("label") == "效果图":
            for sheet in group.get("sheets") or []:
                if isinstance(sheet, dict) and sheet.get("url"):
                    return sheet
    for group in sheet_groups or []:
        if not isinstance(group, dict):
            continue
        for sheet in group.get("sheets") or []:
            if isinstance(sheet, dict) and sheet.get("url"):
                return sheet
    for sheet in sheets or []:
        if isinstance(sheet, dict) and sheet.get("url"):
            return sheet
    return None


def _hero_overlay_copy(unit: dict, hero: dict | None, page_title: str) -> tuple[str, str]:
    unit = unit if isinstance(unit, dict) else {}
    name = str(unit.get("building_name") or "").strip()
    area = str(unit.get("area") or "").strip()
    if name and area:
        title_line = f"{html.escape(name)} · {html.escape(area)}"
    else:
        title_line = html.escape(page_title)
    caption = str(unit.get("hero_caption") or "").strip()
    if caption:
        return title_line, html.escape(caption)
    layout = str(unit.get("layout") or "").strip()
    kind = "实景首图" if hero else "图片"
    sub = f"{html.escape(layout)} · {kind}" if layout else kind
    return title_line, sub


def _share_unit_hero_html(hero: dict, unit: dict, page_title: str) -> str:
    url = str(hero.get("url") or "")
    if not _is_shareable_public_image_url(url):
        return ""
    src = html.escape(url, quote=True)
    alt = html.escape(str(hero.get("title") or "封面图"))
    title_line, sub_line = _hero_overlay_copy(unit, hero, page_title)
    return (
        f'<section class="unit-hero" role="button" tabindex="0" data-preview-src="{src}" data-preview-alt="{alt}">'
        f'<img class="share-preview-img" src="{src}" alt="{alt}" draggable="false">'
        f'<div class="unit-hero-copy"><strong>{title_line}</strong><span>{sub_line}</span></div>'
        "</section>"
    )


def _share_sheet_groups_html(sheet_groups, *, skip_url: str = "") -> str:
    blocks: list[str] = []
    skip = str(skip_url or "").strip()
    for group in sheet_groups or []:
        if not isinstance(group, dict):
            continue
        label = str(group.get("label") or "").strip()
        sheets = [
            sheet
            for sheet in group.get("sheets") or []
            if isinstance(sheet, dict) and str(sheet.get("url") or "").strip() != skip
        ]
        figures = "".join(
            _share_sheet_figure(sheet, group_label=label, with_type_heading=True) for sheet in sheets
        )
        if not label or not figures:
            continue
        blocks.append(f'<section class="unit-group">{figures}</section>')
    return "".join(blocks)


def _share_unit_basic_html(unit: dict) -> str:
    if not isinstance(unit, dict):
        return ""
    rows: list[str] = []
    if unit.get("building_name"):
        rows.append(f"<li><span>楼盘名称</span><strong>{html.escape(str(unit['building_name']))}</strong></li>")
    if unit.get("area"):
        rows.append(f"<li><span>面积</span><strong>{html.escape(str(unit['area']))}</strong></li>")
    if unit.get("layout"):
        rows.append(f"<li><span>户型</span><strong>{html.escape(str(unit['layout']))}</strong></li>")
    if unit.get("folder_name"):
        rows.append(f"<li><span>户号</span><strong>{html.escape(str(unit['folder_name']))}</strong></li>")
    if not rows:
        return ""
    return f'<section class="unit-basic"><h2>基本信息</h2><ul>{"".join(rows)}</ul></section>'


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
    hide_brand = bool(share.get("hide_brand"))
    brand_html = "" if hide_brand else '<p class="brand">鸿扬百科</p>'
    footer = _sharer_footer(share.get("sharer") if isinstance(share.get("sharer"), dict) else {})
    sheet_groups = share.get("sheet_groups") if isinstance(share.get("sheet_groups"), list) else []
    is_unit_gallery = (
        share.get("share_kind") == "unit_gallery"
        or bool(share.get("unit_gallery"))
        or (hide_brand and sheet_groups)
    )
    unit = share.get("unit_gallery") if isinstance(share.get("unit_gallery"), dict) else {}
    page_title = str(share.get("title") or "鸿扬百科")
    main_class = "unit-main" if is_unit_gallery and sheet_groups else ""
    if is_unit_gallery and sheet_groups:
        hero = _pick_hero_sheet(sheet_groups, share.get("sheets"))
        hero_url = str(hero.get("url") or "") if hero else ""
        hero_html = _share_unit_hero_html(hero, unit, page_title) if hero else ""
        unit_article = (
            '<article class="unit-share">'
            f'<header class="unit-top"><h1>{title}</h1></header>'
            f"{hero_html}"
            f"{_share_unit_basic_html(unit)}"
            f"{_share_sheet_groups_html(sheet_groups, skip_url=hero_url)}"
            f"{footer}"
            "</article>"
        )
        main_inner = unit_article
    elif sheet_groups:
        main_inner = (
            f"<header>{brand_html}<h1>{title}</h1></header>"
            f"{_share_sheets_html([])}{_share_sheet_groups_html(sheet_groups)}{footer}"
        )
    else:
        main_inner = (
            f"<header>{brand_html}<h1>{title}</h1></header>"
            f"{_share_sheets_html(share.get('sheets'))}"
            f"{''.join(sections)}"
            f"{footer}"
        )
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
    figure.sheet img {{ display: block; width: 100%; }}
    figure.sheet figcaption {{ padding: 10px 16px 14px; color: #4e5969; font-size: 13px; }}
    .unit-basic {{ margin: 12px 12px 0; padding: 14px 16px; border-radius: 12px; background: #fff; }}
    .unit-basic h2 {{ margin: 0 0 12px; font-size: 16px; }}
    .unit-basic ul {{ margin: 0; padding: 0; list-style: none; }}
    .unit-basic li {{ display: flex; justify-content: space-between; gap: 12px; padding: 8px 0; font-size: 14px; color: #646a73; }}
    .unit-basic li + li {{ border-top: 1px solid #f0f1f3; }}
    .unit-basic strong {{ color: #1f2329; font-weight: 500; }}
    .unit-group {{ margin: 16px 12px 0; }}
    .unit-type-above {{ margin: 0 0 10px; padding: 0 4px; font-size: 18px; font-weight: 600; color: #1f2329; }}
    .unit-group figure.unit-sheet {{ margin: 0 0 16px; }}
    .unit-group figure.unit-sheet img {{ border-radius: 12px; }}
    .unit-share .unit-top {{ padding: 16px 16px 10px; background: #fff; }}
    .unit-share .unit-top h1 {{ margin: 0; font-size: 20px; font-weight: 600; line-height: 1.4; }}
    .unit-hero {{ position: relative; margin: 8px 12px 0; overflow: hidden; border-radius: 12px; background: #e8eaee; cursor: zoom-in; }}
    .unit-hero img {{ display: block; width: 100%; aspect-ratio: 16 / 10; object-fit: cover; }}
    .unit-hero-copy {{ position: absolute; inset: auto 0 0 0; padding: 28px 14px 14px; background: linear-gradient(180deg, rgb(0 0 0 / 0%) 0%, rgb(0 0 0 / 62%) 100%); color: #fff; pointer-events: none; }}
    .unit-hero-copy strong {{ display: block; font-size: 17px; line-height: 1.35; }}
    .unit-hero-copy span {{ display: block; margin-top: 6px; font-size: 13px; opacity: 0.92; }}
    .unit-basic h2 {{ padding: 0; border: 0; }}
    main.unit-main {{ max-width: 480px; background: #f6f7f9; }}
    .sharer {{ border-top: 8px solid #f6f7f9; margin: 12px; border-radius: 10px; background: #fff; }}
    .row {{ display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 16px; font-size: 16px; }}
    .row + .row {{ border-top: 1px solid #f0f1f3; }}
    .phone {{ display: inline-flex; align-items: center; gap: 6px; color: #3370ff; text-decoration: none; }}
    .phone em {{ padding: 2px 10px; border: 1px solid #3370ff; border-radius: 14px; font-style: normal; font-size: 13px; }}
    {_SHARE_IMAGE_PREVIEW_ASSETS}
  </style>
</head>
<body>
  <main class="{main_class}">
    {main_inner}
  </main>
  {_SHARE_IMAGE_PREVIEW_SCRIPT}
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
