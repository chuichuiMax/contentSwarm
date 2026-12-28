"""视频字幕字数、提示词分段和成片提示。"""

import io
import subprocess
from pathlib import Path

import pytest
from fastapi import HTTPException
from PIL import Image

from yuxi.video.service import SUBTITLE_PROMPT_SEED, _job_subtitle, _subtitle_source_images
from yuxi.video.subtitles import (
    _burn_command,
    burn_subtitle_video,
    clean_subtitle_line,
    compose_video_prompt,
    render_subtitle_overlay,
    split_subtitle_prompt,
    subtitle_char_limit,
    subtitle_segment_limit,
    subtitle_style,
    subtitle_styles,
)


def test_subtitle_styles_are_three_bold_sans_presets():
    styles = subtitle_styles()
    assert [item["id"] for item in styles] == ["white-black", "yellow-black", "black-white", "dot-center"]
    assert [item["name"] for item in styles] == ["白字黑边", "黄字黑边", "黑字白边", "居中点题"]
    assert {item["font"] for item in styles[:3]} == {"思源黑体粗体"}
    assert subtitle_style("dot-center")["font"] == "思源黑体"
    assert subtitle_style("dot-center")["shadow"] == "#000000"
    assert subtitle_style("yellow-black")["stroke"] == "#000000"
    with pytest.raises(ValueError):
        subtitle_style("serif")


def test_subtitle_prompt_seed_covers_recognition_and_render():
    recognize, render = split_subtitle_prompt(SUBTITLE_PROMPT_SEED)
    assert "不要长句" in recognize
    assert "不要生僻字" in recognize
    assert "空间和风格" in recognize
    assert "最出彩" in recognize
    assert "不得改字、漏字" in render
    assert "横向 12%–88%" in render
    assert "纵向 18%–82%" in render


def test_subtitle_char_limit_follows_duration():
    assert subtitle_char_limit(5) == 30
    assert subtitle_char_limit(3) == 18
    assert subtitle_char_limit(10) == 40
    assert subtitle_char_limit(15) == 40
    assert subtitle_segment_limit(5, 2) == 18
    assert subtitle_segment_limit(5, 1) == 30


def test_compose_video_prompt_appends_only_when_switch_is_set():
    recognize, render = split_subtitle_prompt(SUBTITLE_PROMPT_SEED)
    assert compose_video_prompt("保持空间", subtitle_enabled=None) == "保持空间"
    off = compose_video_prompt("保持空间", subtitle_enabled=False, render_prompt=render)
    assert "不要出现任何文字" in off
    assert "字幕文字" not in off
    on = compose_video_prompt("保持空间", subtitle_enabled=True, subtitle_text="客厅采光很好", render_prompt=render)
    assert on.startswith("保持空间")
    assert "不要出现任何文字、字幕、标题或水印" in on
    assert "字幕文字" not in on
    assert "不得改字、漏字" not in on
    assert recognize not in on


def test_clean_subtitle_line_drops_punctuation_and_extra_length():
    assert clean_subtitle_line("客厅采光很好。\n解释", 20) == "客厅采光很好"
    assert clean_subtitle_line("一二三四五六七八九十", 4) == "一二三四"


def test_cover_image_stays_a_subtitle_source():
    images = [{"id": "cover"}, {"id": "room"}]
    assert [item["id"] for item in _subtitle_source_images(images, "cover")] == ["cover", "room"]
    assert [item["id"] for item in _subtitle_source_images([{"id": "cover"}], "cover")] == ["cover"]


def test_overlay_uses_selected_style_above_the_logo_band():
    style = subtitle_style("yellow-black")
    image = Image.open(io.BytesIO(render_subtitle_overlay(240, 426, "客厅采光很好", style)))
    assert image.size == (240, 426)
    pixels = list(image.get_flattened_data())
    opaque = [pixel for pixel in pixels if pixel[3] > 200]
    assert any(pixel[0] > 220 and pixel[1] > 180 and pixel[2] < 120 for pixel in opaque)
    assert any(pixel[0] < 30 and pixel[1] < 30 and pixel[2] < 30 for pixel in opaque)
    logo = Image.open(Path("/app/package/yuxi/image_design/assets/hirun-logo.png"))
    from yuxi.image_design.brand_watermark import (
        CONTENT_BRAND_OVERLAY_SCALE,
        LOGO_BOTTOM_MARGIN_RATIO,
        LOGO_WIDTH_RATIO,
    )

    reserved = (
        int(426 * LOGO_BOTTOM_MARGIN_RATIO)
        + int(240 * LOGO_WIDTH_RATIO * logo.height / logo.width)
        + int(426 * 0.025 * CONTENT_BRAND_OVERLAY_SCALE)
    )
    band = pixels[(426 - reserved) * 240 :]
    assert all(pixel[3] == 0 for pixel in band)


def test_dot_center_sits_above_the_lower_third_with_a_shadow():
    style = subtitle_style("dot-center")
    image = Image.open(io.BytesIO(render_subtitle_overlay(240, 426, "客厅", style)))
    pixels = list(image.get_flattened_data())
    opaque = [(index, pixel) for index, pixel in enumerate(pixels) if pixel[3] > 40]
    assert opaque
    assert any(pixel[0] > 220 and pixel[1] > 220 and pixel[2] > 220 for _index, pixel in opaque)
    assert any(pixel[0] < 40 and pixel[1] < 40 and pixel[2] < 40 for _index, pixel in opaque)
    text_bottom = max(index // 240 for index, _pixel in opaque)
    assert abs(text_bottom - int(426 * 0.65)) < 24
    lower = pixels[int(426 * 0.72) * 240 :]
    assert all(pixel[3] == 0 for pixel in lower)


def test_dot_center_fades_in_and_out():
    command = _burn_command(Path("in.mp4"), Path("out.mp4"), [Path("sub.png")], 6, fade=True)
    graph = command[command.index("-filter_complex") + 1]
    assert "fade=t=in:st=0.000:d=0.450:alpha=1" in graph
    assert "fade=t=out:st=5.550:d=0.450:alpha=1" in graph
    assert "-loop" in command


def test_burn_subtitle_video_changes_with_each_image(tmp_path: Path):
    source = tmp_path / "plain.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=0x224466:s=240x426:d=0.6",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(source),
        ],
        check=True,
        capture_output=True,
    )
    burned = burn_subtitle_video(
        source.read_bytes(),
        "",
        subtitle_style("white-black"),
        ["藤编吊灯暖木桌", "木色餐桌玻璃门"],
    )
    output = tmp_path / "burned.mp4"
    output.write_bytes(burned)
    frames = []
    for index, stamp in enumerate((0.1, 0.45)):
        frame = tmp_path / f"frame-{index}.png"
        subprocess.run(
            ["ffmpeg", "-y", "-ss", str(stamp), "-i", str(output), "-frames:v", "1", str(frame)],
            check=True,
            capture_output=True,
        )
        frames.append(Image.open(frame).convert("RGB"))
    assert list(frames[0].getdata()) != list(frames[1].getdata())


def test_burn_subtitle_video_returns_mp4(tmp_path: Path):
    source = tmp_path / "plain.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=0x224466:s=240x426:d=0.3",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(source),
        ],
        check=True,
        capture_output=True,
    )
    burned = burn_subtitle_video(source.read_bytes(), "客厅采光很好", subtitle_style("white-black"))
    assert burned.startswith(b"\x00\x00\x00")
    assert b"ftyp" in burned[:32]


def test_manual_subtitle_must_fit_the_duration():
    with pytest.raises(HTTPException) as empty:
        _job_subtitle({"subtitle_enabled": True, "subtitle_text": ""}, seconds=5)
    assert empty.value.status_code == 400
    enabled, lines = _job_subtitle({"subtitle_enabled": True, "subtitle_text": "客厅采光很好"}, seconds=5)
    assert enabled is True
    assert lines == ["客厅采光很好"]
    enabled, lines = _job_subtitle({"subtitle_enabled": True, "subtitle_text": "客厅"}, seconds=5)
    assert enabled is True
    assert lines == ["客厅"]
    with pytest.raises(HTTPException) as short:
        _job_subtitle({"subtitle_enabled": True, "subtitle_text": "厅"}, seconds=5)
    assert short.value.status_code == 400
    assert short.value.detail == "每句字幕至少 2 个字"
    assert _job_subtitle({}, seconds=5) == (None, [])
    enabled, lines = _job_subtitle(
        {"subtitle_enabled": True, "subtitle_lines": ["藤编吊灯暖木桌", "木色餐桌通透明亮"]},
        seconds=5,
        image_count=2,
    )
    assert enabled is True
    assert len(lines) == 2
    with pytest.raises(HTTPException) as mismatch:
        _job_subtitle(
            {"subtitle_enabled": True, "subtitle_lines": ["藤编吊灯暖木桌"]},
            seconds=5,
            image_count=2,
        )
    assert mismatch.value.status_code == 400
