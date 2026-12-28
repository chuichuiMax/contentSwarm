"""视频字幕：字数上限、配置分段，以及识图出一句字幕。"""

from __future__ import annotations

import asyncio
import base64
import io
import os
import subprocess
import tempfile
from pathlib import Path

from langchain_core.messages import HumanMessage, SystemMessage
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

from yuxi.agents import load_chat_model
from yuxi.image_design.analysis import configured_image_design_vision_model_spec
from yuxi.image_design.brand_watermark import (
    CONTENT_BRAND_OVERLAY_SCALE,
    LOGO_BOTTOM_MARGIN_RATIO,
    LOGO_WIDTH_RATIO,
)
from yuxi.utils import logger

NO_ONSCREEN_TEXT = "画面中不要出现任何文字、字幕、标题或水印。"
NO_MODEL_SUBTITLE = "画面中不要出现任何文字、字幕、标题或水印。"
_FONT_FILE = Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc")
_FONT_REGULAR = Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc")
_FONT_INDEX = 2
_LOGO_FILE = Path(__file__).resolve().parents[1] / "image_design" / "assets" / "hirun-logo.png"
_FADE_SECONDS = 0.45
SUBTITLE_STYLE_DEFAULT = "white-black"
_SUBTITLE_STYLES = (
    {"id": "white-black", "name": "白字黑边", "font": "思源黑体粗体", "fill": "#FFFFFF", "stroke": "#000000"},
    {"id": "yellow-black", "name": "黄字黑边", "font": "思源黑体粗体", "fill": "#FFE14A", "stroke": "#000000"},
    {"id": "black-white", "name": "黑字白边", "font": "思源黑体粗体", "fill": "#1A1A1A", "stroke": "#FFFFFF"},
    {
        "id": "dot-center",
        "name": "居中点题",
        "font": "思源黑体",
        "fill": "#FFFFFF",
        "stroke": "",
        "shadow": "#000000",
        "layout": "dot-center",
        "sample": "· 客厅 ·",
    },
)


def subtitle_styles() -> list[dict[str, str]]:
    return [dict(item) for item in _SUBTITLE_STYLES]


def subtitle_style(style_id: str) -> dict[str, str]:
    found = next((item for item in _SUBTITLE_STYLES if item["id"] == style_id), None)
    if found is None:
        raise ValueError(style_id)
    return dict(found)


def render_subtitle_overlay(width: int, height: int, text: str, style: dict[str, str]) -> bytes:
    """按选中样式把字幕画到透明图层上。描边样式留在水印带上方，居中点题离底部 35%。"""
    dot_center = style.get("layout") == "dot-center"
    line = _dot_label(text) if dot_center else "".join((text or "").split())
    if not line:
        raise ValueError("字幕为空")
    if width < 16 or height < 16:
        raise ValueError("成片尺寸无效")
    font_file = _font_file(style)
    font_size = max(16, int(width * 0.052))
    stroke = 0 if dot_center else max(2, round(font_size * 0.08))
    font = ImageFont.truetype(str(font_file), font_size, index=_FONT_INDEX)
    rows = _wrap_subtitle(line, font, int(width * 0.76), stroke)
    image = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    gap = max(2, int(font_size * 0.2))
    boxes = [draw.textbbox((0, 0), row, font=font, stroke_width=stroke) for row in rows]
    block = sum(box[3] - box[1] for box in boxes) + gap * (len(rows) - 1)
    if dot_center:
        top = height - int(height * 0.35) - block
    else:
        with Image.open(_LOGO_FILE) as logo:
            logo_ratio = logo.height / logo.width
        reserved = (
            int(height * LOGO_BOTTOM_MARGIN_RATIO)
            + int(width * LOGO_WIDTH_RATIO * logo_ratio)
            + int(height * 0.025 * CONTENT_BRAND_OVERLAY_SCALE)
        )
        top = max(int(height * 0.18), height - reserved - block)
    fill = _rgba(style["fill"])
    if dot_center:
        _paint_shadow(image, rows, boxes, font, top, gap, font_size, style.get("shadow") or "#000000")
        draw = ImageDraw.Draw(image)
    stroke_fill = _rgba(style["stroke"]) if stroke else fill
    y = top
    for row, box in zip(rows, boxes, strict=True):
        x = (width - (box[2] - box[0])) // 2 - box[0]
        draw.text(
            (x, y - box[1]),
            row,
            font=font,
            fill=fill,
            stroke_width=stroke,
            stroke_fill=stroke_fill,
        )
        y += box[3] - box[1] + gap
    output = io.BytesIO()
    image.save(output, format="PNG")
    return output.getvalue()


def subtitle_windows_from_weights(weights: list[float], duration: float) -> list[tuple[float, float]]:
    """按各句权重把整段成片时间分完，最后一句收到片尾。"""
    if duration <= 0 or not weights:
        return []
    total = sum(max(0.0, float(item)) for item in weights) or float(len(weights))
    windows: list[tuple[float, float]] = []
    cursor = 0.0
    for index, weight in enumerate(weights):
        span = duration * (max(0.0, float(weight)) / total)
        end = duration if index == len(weights) - 1 else min(duration, cursor + span)
        windows.append((cursor, end))
        cursor = end
    return windows


def burn_subtitle_video(
    video: bytes,
    text: str,
    style: dict[str, str],
    lines: list[str] | None = None,
    weights: list[float] | None = None,
) -> bytes:
    rows = [item.strip() for item in (lines or []) if item and item.strip()] or [text.strip()]
    if not rows or not rows[0]:
        raise ValueError("字幕为空")
    with tempfile.TemporaryDirectory() as folder:
        source = Path(folder) / "in.mp4"
        output = Path(folder) / "out.mp4"
        source.write_bytes(video)
        width, height = _video_size(source)
        duration = _video_duration(source)
        overlays = []
        for index, row in enumerate(rows):
            path = Path(folder) / f"sub-{index}.png"
            path.write_bytes(render_subtitle_overlay(width, height, row, style))
            overlays.append(path)
        windows = None
        if weights:
            if len(weights) != len(rows):
                raise ValueError("字幕时长和句数不一致")
            windows = subtitle_windows_from_weights(weights, duration)
        command = _burn_command(
            source,
            output,
            overlays,
            duration,
            fade=style.get("layout") == "dot-center",
            windows=windows,
        )
        process = subprocess.run(command, capture_output=True, check=False)
        if process.returncode != 0 or not output.is_file():
            detail = process.stderr.decode("utf-8", errors="ignore")[-400:]
            raise RuntimeError(f"压字幕失败：{detail}")
        return output.read_bytes()


def _burn_command(
    source: Path,
    output: Path,
    overlays: list[Path],
    duration: float,
    *,
    fade: bool = False,
    windows: list[tuple[float, float]] | None = None,
) -> list[str]:
    command = ["ffmpeg", "-y", "-i", str(source)]
    for path in overlays:
        if fade:
            command.extend(["-loop", "1", "-i", str(path)])
        else:
            command.extend(["-i", str(path)])
    if not fade and len(overlays) == 1:
        graph = "[0:v][1:v]overlay=0:0:format=auto[vout]"
    elif not fade:
        step = duration / len(overlays)
        parts = []
        previous = "0:v"
        for index in range(len(overlays)):
            if windows:
                start, end = windows[index]
            else:
                start = index * step
                end = duration if index == len(overlays) - 1 else (index + 1) * step
            target = "vout" if index == len(overlays) - 1 else f"v{index}"
            parts.append(f"[{previous}][{index + 1}:v]overlay=0:0:enable='between(t,{start:.3f},{end:.3f})'[{target}]")
            previous = target
        graph = ";".join(parts)
    else:
        parts = []
        previous = "0:v"
        timed = windows or _subtitle_windows(len(overlays), duration)
        for index, (start, end) in enumerate(timed):
            fade_in, fade_out = _fade_lengths(start, end)
            faded = f"s{index}"
            target = "vout" if index == len(overlays) - 1 else f"v{index}"
            parts.append(
                f"[{index + 1}:v]format=rgba,"
                f"fade=t=in:st={start:.3f}:d={fade_in:.3f}:alpha=1,"
                f"fade=t=out:st={end - fade_out:.3f}:d={fade_out:.3f}:alpha=1[{faded}]"
            )
            parts.append(
                f"[{previous}][{faded}]overlay=0:0:shortest=1:format=auto:"
                f"enable='between(t,{start:.3f},{end:.3f})'[{target}]"
            )
            previous = target
        graph = ";".join(parts)
    command.extend(
        [
            "-filter_complex",
            graph,
            "-map",
            "[vout]",
            "-map",
            "0:a?",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "18",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "copy",
            "-movflags",
            "+faststart",
            str(output),
        ]
    )
    return command


def _font_file(style: dict[str, str]) -> Path:
    if style.get("layout") == "dot-center":
        path = _FONT_REGULAR if _FONT_REGULAR.is_file() else _FONT_FILE
        if not path.is_file():
            raise RuntimeError("缺少思源黑体")
        return path
    if not _FONT_FILE.is_file():
        raise RuntimeError("缺少思源黑体粗体")
    return _FONT_FILE


def _dot_label(text: str) -> str:
    line = " ".join((text or "").split())
    if not line:
        return ""
    if line.startswith("·") and line.endswith("·"):
        return line
    return f"· {line} ·"


def _paint_shadow(
    image: Image.Image,
    rows: list[str],
    boxes: list[tuple[int, int, int, int]],
    font: ImageFont.FreeTypeFont,
    top: int,
    gap: int,
    font_size: int,
    color: str,
) -> None:
    layer = Image.new("RGBA", image.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    red, green, blue, _alpha = _rgba(color)
    offset = max(2, round(font_size * 0.08))
    y = top
    width = image.size[0]
    for row, box in zip(rows, boxes, strict=True):
        x = (width - (box[2] - box[0])) // 2 - box[0]
        draw.text((x + offset, y - box[1] + offset), row, font=font, fill=(red, green, blue, 170))
        y += box[3] - box[1] + gap
    blurred = layer.filter(ImageFilter.GaussianBlur(radius=max(1, round(font_size * 0.12))))
    image.alpha_composite(blurred)


def _subtitle_windows(count: int, duration: float) -> list[tuple[float, float]]:
    if count <= 1:
        return [(0.0, duration)]
    step = duration / count
    windows = []
    for index in range(count):
        start = index * step
        end = duration if index == count - 1 else (index + 1) * step
        windows.append((start, end))
    return windows


def _fade_lengths(start: float, end: float) -> tuple[float, float]:
    span = max(0.0, end - start)
    fade = min(_FADE_SECONDS, span / 3) if span else 0.0
    if fade <= 0:
        fade = 0.001
    return fade, fade


def _wrap_subtitle(text: str, font: ImageFont.FreeTypeFont, max_width: int, stroke: int) -> list[str]:
    rows: list[str] = []
    current = ""
    for char in text:
        trial = current + char
        bbox = font.getbbox(trial, stroke_width=stroke)
        if current and bbox[2] - bbox[0] > max_width:
            rows.append(current)
            current = char
        else:
            current = trial
    if current:
        rows.append(current)
    return rows


def _rgba(color: str) -> tuple[int, int, int, int]:
    raw = str(color or "").removeprefix("#")
    if len(raw) != 6:
        raise ValueError(color)
    return tuple(int(raw[index : index + 2], 16) for index in (0, 2, 4)) + (255,)


def _video_size(path: Path) -> tuple[int, int]:
    process = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=width,height",
            "-of",
            "csv=p=0:s=x",
            str(path),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    parts = process.stdout.strip().split("x")
    if process.returncode != 0 or len(parts) != 2:
        raise RuntimeError("读取成片尺寸失败")
    return int(parts[0]), int(parts[1])


def _video_duration(path: Path) -> float:
    process = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "csv=p=0",
            str(path),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    try:
        duration = float(process.stdout.strip())
    except ValueError:
        duration = 0
    if process.returncode != 0 or duration <= 0:
        raise RuntimeError("读取成片时长失败")
    return duration


_RECOGNIZE_MARK = "【识图字幕】"
_RENDER_MARK = "【成片字幕】"
_PUNCT = set("，。！？、；：,.!?;:\"'“”‘’（）()[]【】《》<>…—-~·")


def subtitle_char_limit(seconds: int) -> int:
    """每秒 6 个字，整句最少 4 字、最多 40 字。"""
    return min(40, max(4, int(seconds) * 6))


def subtitle_segment_limit(seconds: int, count: int) -> int:
    """每一张参考图对应一段时间，字数按这一段的秒数计算。"""
    count = max(1, int(count))
    slice_seconds = max(1, (int(seconds) + count - 1) // count)
    return subtitle_char_limit(slice_seconds)


def subtitle_char_count(text: str) -> int:
    return sum(1 for char in text or "" if not char.isspace())


def split_subtitle_prompt(raw: str) -> tuple[str, str]:
    """配置正文分成识图提示和成片提示。没有分段标记时两段都用全文。"""
    body = (raw or "").replace("\r\n", "\n").strip()
    if _RECOGNIZE_MARK in body and _RENDER_MARK in body:
        head, render = body.split(_RENDER_MARK, 1)
        recognize = head.split(_RECOGNIZE_MARK, 1)[-1].strip()
        return recognize, render.strip()
    return body, body


def compose_video_prompt(
    prompt: str,
    *,
    subtitle_enabled: bool | None,
    subtitle_text: str = "",
    render_prompt: str = "",
) -> str:
    """画面描述保持原样。打开字幕时不让模型画字，成片后再按样式压上。"""
    del subtitle_text, render_prompt
    base = (prompt or "").strip()
    if subtitle_enabled is None:
        return base
    note = NO_MODEL_SUBTITLE if subtitle_enabled else NO_ONSCREEN_TEXT
    return f"{base}\n{note}".strip()


def clean_subtitle_line(raw: str, limit: int) -> str:
    text = (raw or "").strip().splitlines()[0] if (raw or "").strip() else ""
    text = text.strip("「」\"'“”‘’")
    chars = [char for char in text if not char.isspace() and char not in _PUNCT]
    return "".join(chars)[: max(0, limit)]


def _jpeg_data_url(data: bytes) -> str:
    with Image.open(io.BytesIO(data)) as source:
        image = ImageOps.exif_transpose(source).convert("RGB")
        image.thumbnail((1600, 1600), Image.Resampling.LANCZOS)
        output = io.BytesIO()
        image.save(output, format="JPEG", quality=88, optimize=True)
    encoded = base64.b64encode(output.getvalue()).decode("ascii")
    return f"data:image/jpeg;base64,{encoded}"


def _response_text(response: object) -> str:
    text = getattr(response, "text", None)
    if isinstance(text, str) and text.strip():
        return text.strip()
    content = getattr(response, "content", None)
    if isinstance(content, str) and content.strip():
        return content.strip()
    if isinstance(content, list):
        parts = [str(item.get("text", "")) for item in content if isinstance(item, dict)]
        if "".join(parts).strip():
            return "".join(parts).strip()
    return ""


async def recognize_subtitle_from_images(
    images: list[bytes], *, instruction: str, limit: int, per_image: bool = False
) -> str:
    if not images:
        raise ValueError("请先选择参考图")
    try:
        model = load_chat_model(
            fully_specified_name=configured_image_design_vision_model_spec(),
            temperature=0,
        )
    except Exception as exc:
        raise ValueError("识图模型不可用，请稍后重试或自己填写字幕") from exc
    content: list[dict] = [
        {
            "type": "text",
            "text": (
                f"{(instruction or '').strip()}\n\n字数上限：{limit} 个汉字。"
                + (
                    "若上文要求多张图合成一句，忽略它。只根据这一张图写一句，不要写其他画面。"
                    "空间和风格写具体，并带上这张图最出彩的一点。不要分点，不要解释。"
                    if per_image
                    else "按图片顺序合成一句。"
                )
            ),
        }
    ]
    for data in images:
        try:
            url = _jpeg_data_url(data)
        except Exception as exc:
            raise ValueError("参考图无法读取") from exc
        content.append({"type": "image_url", "image_url": {"url": url}})
    timeout = float(os.getenv("IMAGE_DESIGN_VISION_TIMEOUT_SECONDS", "50"))
    try:
        response = await asyncio.wait_for(
            model.ainvoke(
                [
                    SystemMessage(content="你只输出一句字幕，不要解释。"),
                    HumanMessage(content=content),
                ]
            ),
            timeout=timeout,
        )
    except TimeoutError as exc:
        raise ValueError("识图超时，请稍后重试") from exc
    except Exception as exc:
        logger.exception("subtitle recognize failed")
        raise ValueError("识图失败，请稍后重试或自己填写字幕") from exc
    line = clean_subtitle_line(_response_text(response), limit)
    if subtitle_char_count(line) < 2:
        raise ValueError("没有从图片里写出足够的字幕，请换一张图或自己填写")
    return line
