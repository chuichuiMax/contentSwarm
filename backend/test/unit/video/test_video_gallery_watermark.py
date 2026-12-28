from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest
from PIL import Image

from yuxi.video.watermark import burn_gallery_watermark_video, watermark_windows


def test_watermark_windows_cover_full_video_when_every_image_needs_logo():
    assert watermark_windows([True, True], 10) == [(0.0, 10)]
    assert watermark_windows([False, False], 10) == []
    assert watermark_windows([], 10) == []


def test_watermark_windows_follow_each_reference_image():
    assert watermark_windows([True, False], 10) == [(0.0, 5.0)]
    assert watermark_windows([False, True], 10) == [(5.0, 10)]
    assert watermark_windows([True, False, True], 9) == [(0.0, 3.0), (6.0, 9)]


def test_store_video_skips_watermark_for_talking_jobs():
    source = Path(__file__).resolve().parents[3] / "package" / "yuxi" / "video" / "worker.py"
    text = source.read_text(encoding="utf-8")
    assert 'if request.get("kind") != "talking":' in text
    assert "burn_gallery_watermark_video" in text


@pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="ffmpeg required")
def test_burn_gallery_watermark_marks_only_case_image_half(tmp_path: Path):
    source = tmp_path / "plain.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=0x224466:s=240x426:d=1.0",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(source),
        ],
        check=True,
        capture_output=True,
    )
    burned = burn_gallery_watermark_video(source.read_bytes(), [True, False])
    output = tmp_path / "burned.mp4"
    output.write_bytes(burned)
    frames = []
    for index, stamp in enumerate((0.2, 0.8)):
        frame = tmp_path / f"frame-{index}.png"
        subprocess.run(
            ["ffmpeg", "-y", "-ss", str(stamp), "-i", str(output), "-frames:v", "1", str(frame)],
            check=True,
            capture_output=True,
        )
        frames.append(Image.open(frame).convert("RGB"))
    first_bottom = _bottom_center_luma(frames[0])
    second_bottom = _bottom_center_luma(frames[1])
    assert first_bottom > second_bottom + 15


def _bottom_center_luma(image: Image.Image) -> float:
    width, height = image.size
    samples = [
        image.getpixel((x, y)) for y in range(height - 40, height - 8) for x in range(width // 2 - 30, width // 2 + 30)
    ]
    return sum(sum(pixel) / 3 for pixel in samples) / len(samples)
