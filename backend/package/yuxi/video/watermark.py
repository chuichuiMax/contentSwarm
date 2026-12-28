"""自由创作成片按案例图库同样的位置压鸿扬家装水印。"""

from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

from yuxi.services.material_watermark import render_gallery_watermark_overlay
from yuxi.video.subtitles import _video_duration, _video_size

NO_SOURCE_WATERMARK = "参考图中的品牌水印不要保留在成片画面中。"


def watermark_windows(flags: list[bool], duration: float) -> list[tuple[float, float]]:
    if not flags or not any(flags) or duration <= 0:
        return []
    if all(flags):
        return [(0.0, duration)]
    step = duration / len(flags)
    windows = []
    for index, needed in enumerate(flags):
        if not needed:
            continue
        start = index * step
        end = duration if index == len(flags) - 1 else (index + 1) * step
        windows.append((start, end))
    return windows


def burn_gallery_watermark_video(video: bytes, flags: list[bool]) -> bytes:
    if not flags or not any(flags):
        return video
    with tempfile.TemporaryDirectory() as folder:
        source = Path(folder) / "in.mp4"
        overlay = Path(folder) / "watermark.png"
        output = Path(folder) / "out.mp4"
        source.write_bytes(video)
        width, height = _video_size(source)
        duration = _video_duration(source)
        windows = watermark_windows(flags, duration)
        if not windows:
            return video
        overlay.write_bytes(render_gallery_watermark_overlay(width, height))
        command = _burn_command(source, overlay, output, windows, duration)
        process = subprocess.run(command, capture_output=True, check=False)
        if process.returncode != 0 or not output.is_file():
            detail = process.stderr.decode("utf-8", errors="ignore")[-400:]
            raise RuntimeError(f"压水印失败：{detail}")
        return output.read_bytes()


def _burn_command(
    source: Path,
    overlay: Path,
    output: Path,
    windows: list[tuple[float, float]],
    duration: float,
) -> list[str]:
    command = ["ffmpeg", "-y", "-i", str(source), "-i", str(overlay)]
    if len(windows) == 1 and windows[0] == (0.0, duration):
        graph = "[0:v][1:v]overlay=0:0:format=auto[vout]"
    else:
        parts = []
        previous = "0:v"
        for index, (start, end) in enumerate(windows):
            target = "vout" if index == len(windows) - 1 else f"v{index}"
            parts.append(
                f"[{previous}][1:v]overlay=0:0:format=auto:enable='between(t,{start:.3f},{end:.3f})'[{target}]"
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
